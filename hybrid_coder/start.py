"""Personal one-argument launcher with local defaults and checkout updates."""

from contextlib import contextmanager, suppress
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from .implement import branch_state, check_environment, read_record
from .live_worker import LiveWorker, settings
from .m2_batch import lock, probe
from .plan import LOG, STATE
from .brief import Feature, identity, load_inputs, profile_path, select_id
from .plan_git import GitError, fetch_head, git, remote_location, target_origin
from .project001 import ROOT
from .progress import Progress
from .quality import check_tool
from .workspace import export_tree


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
    if controller and git(checkout, "branch", "--show-current").strip() != branch.encode():
        print("Keeping your selected Hybrid Coder revision. Skipping the controller update.", flush=True)
        return
    if git(checkout, "status", "--porcelain").strip():
        if controller:
            print("Using your local Hybrid Coder edits. Skipping the controller update.", flush=True)
            return
        raise ValueError(f"{checkout} has local changes. Commit or stash them, then run the start script again.")
    git(checkout, "fetch", "--no-tags", "--no-recurse-submodules", "origin",
        f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    remote = git(checkout, "rev-parse", f"refs/remotes/origin/{branch}").strip()
    local = git(checkout, "rev-parse", "HEAD").strip()
    if not controller:
        # Git may otherwise replace ignored progress files during an update.
        if git(checkout, "ls-tree", remote.decode(), "--", STATE, LOG):
            raise ValueError(f"Keep {STATE} and {LOG} untracked. Local progress was preserved.")
    if controller and local != remote:
        ancestor = git(checkout, "merge-base", "HEAD", f"refs/remotes/origin/{branch}").strip()
        if ancestor == remote:
            print("Using your local Hybrid Coder commits. Skipping the controller update.", flush=True)
            return
    git(checkout, "switch", "--no-overwrite-ignore", "--", branch)
    ahead = git(checkout, "rev-list", "--count", f"refs/remotes/origin/{branch}..HEAD").strip()
    if ahead != b"0":
        raise ValueError(f"{checkout} has commits outside origin/{branch}. Reconcile that branch before restarting.")
    git(checkout, "merge", "--no-overwrite-ignore", "--ff-only", f"refs/remotes/origin/{branch}")


def checkout_origin(origin, destination, branch):
    if destination.exists() or destination.is_symlink():
        try:
            checkout, _, actual = target_origin(destination, branch)
        except GitError as error:
            raise ValueError(f"{destination} is not a checkout with an origin. Change HYBRID_CODER_ROOT in .env.") from error
        if checkout != destination.resolve() or repo_identity(actual) != repo_identity(origin):
            raise ValueError(f"{destination} belongs to another repository. Change HYBRID_CODER_ROOT in .env.")
        return actual
    return None


def ensure_checkout(origin, destination, branch):
    if checkout_origin(origin, destination, branch):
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


def check_setup(branch, origin, destination):
    with tempfile.TemporaryDirectory(prefix="hybrid-check-") as temporary:
        root = Path(temporary)
        target = root / "target"
        if origin:
            existing = checkout_origin(origin, destination, branch)
            print(f"Checking the committed plan on {branch}", flush=True)
            repo = root / "objects.git"
            git(root, "init", "--bare", "--template=", repo.name)
            with git_credentials():
                head = fetch_head(repo, existing or origin, f"refs/heads/{branch}")
            export_tree(repo, head, target, 60)
            key = identity(existing or origin, f"refs/heads/{branch}")
            plan = load_inputs(target, key, branch)
            if existing:
                state, _, _, _ = branch_state(destination, branch)
                saved = read_record(state / plan.milestone)
                if saved and head not in (saved["binding"]["base"], saved.get("commit")):
                    raise ValueError(f"Milestone {plan.milestone} is pinned to {saved['binding']['base'][:12]}. "
                                     f"Use a new milestone ID for {head[:12]} on {branch}.")
            if isinstance(plan, Feature):
                policy = plan.policy
                print(f"Brief OK - {plan.milestone} - {head} - review {plan.review}")
                print(f"Profile {profile_path(key)} - scope {policy['pattern']} - create {policy['create']} - exclude {policy['protect']}")
                print(f"Mandatory regressions {sum(c['origin']=='regression' for c in plan.checks.values())} groups. "
                      f"Independent gaps {', '.join(plan.gaps) or 'none'}.")
            else:
                print(f"Plan OK · {plan.milestone} · {head} · {len(plan.tasks)} tasks · review {plan.review}", flush=True)
            if (target / plan.notes_path).exists():
                print("Implementation notes already exist. Review that commit and use a new ID for new work.", flush=True)
        else:
            (target / ".hybrid").mkdir(parents=True)
        check_tool()
        print("Ruff OK", flush=True)
        check_environment(target)
        print("Sandbox OK. Checking /models and a short /chat/completions request.", flush=True)
        worker = LiveWorker(settings(), no_seed=True)
        digest = worker.identity["origin_digest"]
        with lock(Path.home() / ".cache/hybrid-coder/leases" / digest) as lease:
            probe(worker, root, lease)
    print("Setup check passed. No project source sent, no tasks started, no push attempted.")
    return 0


def launch_plan(origin, destination, branch):
    # Never write diagnostics into an unrelated checkout or replace an active run's state.
    checkout_origin(origin, destination, branch)
    try:
        ensure_checkout(origin, destination, branch)
        return select_id(destination, f"refs/remotes/origin/{branch}")
    except (ValueError, OSError) as error:
        with suppress(ValueError, OSError):
            if checkout_origin(origin, destination, branch):
                state, _, _, _ = branch_state(destination, branch)
                with lock(state / "run.lock"):
                    Progress(destination, branch).stopped(error)
        raise


def start(repo_url, *, check=False, retry_blocked=True):
    overrides = ENV_KEYS.intersection(os.environ)
    load_env(ROOT / ".env")
    if overrides:
        print("Shell settings take precedence over .env for " + ", ".join(sorted(overrides)), flush=True)
    root = Path(os.environ.get("HYBRID_CODER_ROOT") or "/mnt/c/src/").expanduser().resolve()
    branch = os.environ.get("HYBRID_CODER_BRANCH") or "main"
    for command in ("git", "bwrap", "prlimit"):
        if not shutil.which(command):
            raise ValueError(f"Install git, bubblewrap and util-linux in WSL. Missing command {command}.")
    git(ROOT, "check-ref-format", f"refs/heads/{branch}")
    try:
        origin = remote_location(repo_url, Path.cwd()) if repo_url else None
        destination = target_path(origin, root) if origin else None
        if destination and destination.resolve() == ROOT:
            raise ValueError("Choose a target checkout separate from the Hybrid Coder installation.")
        if check:
            return check_setup(branch, origin, destination)
        root.mkdir(parents=True, exist_ok=True)
        with git_credentials():
            print("Checking for Hybrid Coder updates", flush=True)
            update_checkout(ROOT, "main", controller=True)
            install_launchers(ROOT)
            milestone = launch_plan(origin, destination, branch)
            print(f"Starting milestone {milestone} on {branch} with push enabled", flush=True)
            command = [sys.executable, "-B", str(ROOT / "bin/hybrid-coder"), "implement",
                       "--branch", branch, "--milestone", milestone, "--push"]
            if not retry_blocked:
                command.append("--no-retry-blocked")
            return subprocess.run(command, cwd=destination).returncode
    except GitError as error:
        raise ValueError(f"{error} Check Git access and that origin/{branch} exists. Credentials can be set in .env.") from error
