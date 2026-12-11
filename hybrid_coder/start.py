"""Personal one-argument launcher with local defaults and checkout updates."""

from contextlib import contextmanager
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from .plan import PLAN_FILE, identifier, parse_json
from .plan_git import GitError, git, remote_location, target_origin
from .project001 import ROOT


ENV_KEYS = {"HYBRID_CODER_ROOT", "HYBRID_CODER_BASE_URL", "HYBRID_CODER_API_KEY",
            "HYBRID_CODER_BRANCH", "HYBRID_CODER_MODEL", "GITHUB_TOKEN"}


def load_env(path):
    if not path.is_file():
        raise ValueError(f"Copy .env.example to {path} and set your model API URL first.")
    values = {}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"(?:export\s+)?([A-Z_][A-Z_0-9]*)\s*=\s*(.*)", line)
        if not match or match[1] not in ENV_KEYS:
            raise ValueError(f"Unsupported setting on .env line {number}. See .env.example.")
        try:
            parts = shlex.split(match[2])
        except ValueError:
            raise ValueError(f"Invalid quoting on .env line {number}.") from None
        comment = next((index for index, part in enumerate(parts) if part.startswith("#")), len(parts))
        # A comment follows the value. A quoted token starting with # is a value.
        if comment > 0 or match[2].lstrip().startswith("#"):
            parts = parts[:comment]
        if len(parts) > 1 or (parts and "\0" in parts[0]):
            raise ValueError(f"Quote values containing spaces on .env line {number}.")
        if match[1] in values:
            raise ValueError(f"Duplicate setting {match[1]} on .env line {number}.")
        values[match[1]] = parts[0] if parts else ""
    for key, value in values.items():
        os.environ.setdefault(key, value)


def repo_identity(origin):
    if "://" in origin:
        parsed = urlsplit(origin)
        host, path = parsed.hostname.lower(), parsed.path
        port = parsed.port
        if port and (parsed.scheme, port) not in (("https", 443), ("ssh", 22)):
            host += f":{port}"
    elif ":" in origin:
        host, path = origin.split(":", 1)
        host = host.rsplit("@", 1)[-1].lower()
    else:
        return ("local", str(Path(origin).resolve()))
    return host, path.strip("/").removesuffix(".git")


def target_path(origin, root):
    name = repo_identity(origin)[1].rsplit("/", 1)[-1].removesuffix(".git")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", name) or name in (".", ".."):
        raise ValueError("The repository URL must end with a usable repository name.")
    return root / name


def update_checkout(checkout, branch, *, controller=False):
    if git(checkout, "status", "--porcelain").strip():
        if controller:
            print("Hybrid Coder has local edits; using the installed working copy.", flush=True)
            return
        raise ValueError(f"{checkout} has local changes. Commit or stash them, then run the start script again.")
    git(checkout, "fetch", "--no-tags", "--no-recurse-submodules", "origin",
        f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    remote = git(checkout, "rev-parse", f"refs/remotes/origin/{branch}").strip()
    local = git(checkout, "rev-parse", "HEAD").strip()
    if controller and local != remote:
        ancestor = git(checkout, "merge-base", "HEAD", f"refs/remotes/origin/{branch}").strip()
        if ancestor == remote:
            print("Hybrid Coder has local commits; using the installed revision.", flush=True)
            return
    git(checkout, "switch", branch)
    ahead = git(checkout, "rev-list", "--count", f"refs/remotes/origin/{branch}..HEAD").strip()
    if ahead != b"0":
        raise ValueError(f"{checkout} has commits outside origin/{branch}. Reconcile that branch before restarting.")
    git(checkout, "merge", "--ff-only", f"refs/remotes/origin/{branch}")


def ensure_checkout(origin, destination, branch):
    if destination.exists() or destination.is_symlink():
        try:
            checkout, _, actual = target_origin(destination, branch)
        except GitError as error:
            raise ValueError(f"{destination} is not a checkout with an origin. Change HYBRID_CODER_ROOT in .env.") from error
        if checkout != destination.resolve() or repo_identity(actual) != repo_identity(origin):
            raise ValueError(f"{destination} belongs to another repository. Change HYBRID_CODER_ROOT in .env.")
        print(f"Updating target in {destination}", flush=True)
        update_checkout(destination, branch)
        return
    print(f"Cloning target into {destination}", flush=True)
    with tempfile.TemporaryDirectory(prefix=".hybrid-clone-", dir=destination.parent) as temporary:
        staged = Path(temporary) / "checkout"
        git(destination.parent, "clone", "--branch", branch, "--no-tags", "--", origin, str(staged), timeout=180)
        staged.rename(destination)


def install_launchers(controller):
    bin_dir = Path.home() / ".local/bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for name, source in (("hybrid-coder", controller / "bin/hybrid-coder"),
                         ("hybrid-coder-start.sh", controller / "hybrid-coder-start.sh")):
        destination = bin_dir / name
        if destination.is_symlink():
            if destination.resolve() == source.resolve():
                continue
            destination.unlink()
        elif destination.exists():
            raise ValueError(f"{destination} is a regular file. Move it before installing this launcher.")
        destination.symlink_to(source)


@contextmanager
def git_credentials():
    if not os.environ.get("GITHUB_TOKEN"):
        yield
        return
    previous = {key: os.environ.get(key) for key in ("GIT_ASKPASS", "GIT_TERMINAL_PROMPT")}
    with tempfile.TemporaryDirectory(prefix="hybrid-git-") as temporary:
        helper = Path(temporary) / "askpass"
        helper.write_text('#!/bin/sh\ncase "$1" in\n*Username*) printf "%s\\n" "x-access-token" ;;\n'
                          '*) printf "%s\\n" "$GITHUB_TOKEN" ;;\nesac\n', encoding="utf-8")
        helper.chmod(0o700)
        os.environ.update(GIT_ASKPASS=str(helper), GIT_TERMINAL_PROMPT="0")
        try:
            yield
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def start(repo_url):
    load_env(ROOT / ".env")
    root = Path(os.environ.get("HYBRID_CODER_ROOT") or "/mnt/c/src/").expanduser().resolve()
    branch = os.environ.get("HYBRID_CODER_BRANCH") or "main"
    for command in ("git", "bwrap", "prlimit"):
        if not shutil.which(command):
            raise ValueError(f"Install git, bubblewrap and util-linux in WSL. Missing command {command}.")
    git(ROOT, "check-ref-format", f"refs/heads/{branch}")
    origin = remote_location(repo_url, Path.cwd())
    destination = target_path(origin, root)
    if destination.resolve() == ROOT:
        raise ValueError("Choose a target checkout separate from the Hybrid Coder installation.")
    root.mkdir(parents=True, exist_ok=True)
    try:
        with git_credentials():
            print("Checking for Hybrid Coder updates", flush=True)
            update_checkout(ROOT, "main", controller=True)
            install_launchers(ROOT)
            ensure_checkout(origin, destination, branch)
            plan = destination / PLAN_FILE
            if not plan.is_file():
                raise ValueError(f"Commit {PLAN_FILE} to {branch} in the target repository first. See docs/plan-to-push.md.")
            raw = parse_json(git(destination, "show", f"refs/remotes/origin/{branch}:{PLAN_FILE}"), PLAN_FILE)
            milestone = identifier(raw.get("milestone") if isinstance(raw, dict) else None)
            print(f"Starting milestone {milestone} on {branch} with push enabled", flush=True)
            return subprocess.run([sys.executable, "-B", str(ROOT / "bin/hybrid-coder"), "implement",
                                   "--branch", branch, "--milestone", milestone, "--push"], cwd=destination).returncode
    except GitError as error:
        raise ValueError(f"{error} Check Git access and that origin/{branch} exists. Credentials can be set in .env.") from error
