"""Pin and publish Git objects through one explicitly selected branch."""

import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import unquote, urlsplit

from .controller import artifact
from .workspace import export_tree, snapshot, tree_hash


class GitError(ValueError):
    pass


def git(directory, *arguments, data=None, env=None, lease=None, timeout=60, hooks=os.devnull):
    command = ["git", "--no-replace-objects", "-C", str(directory), "-c", f"core.hooksPath={hooks}",
               "-c", "protocol.ext.allow=never", *arguments]
    environment = {k: v for k, v in os.environ.items() if k not in {
        "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_NAMESPACE",
    }}
    environment.update(GIT_TERMINAL_PROMPT="0", **(env or {}))
    try:
        result = subprocess.run(command, input=data, stdin=subprocess.DEVNULL if data is None else None,
                                env=environment, capture_output=True, timeout=timeout,
                                pass_fds=() if lease is None else (lease,))
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"Git {arguments[0]} timed out.") from exc
    if result.returncode:
        raise GitError(f"Git {arguments[0]} failed with exit {result.returncode}.")
    return result.stdout


def remote_location(value, checkout):
    if not value or value.startswith("-") or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid origin URL.")
    if "://" in value:
        url = urlsplit(value)
        if url.scheme == "file" and url.netloc in ("", "localhost"):
            return str(Path(unquote(url.path)).resolve())
        if (url.scheme in ("https", "ssh") and url.hostname and not url.password and not url.query
                and not url.fragment and (url.scheme != "https" or not url.username)):
            return value
        raise ValueError("Use origin over SSH or HTTPS without embedded credentials, or a local Git repository.")
    if ":" in value:
        if re.fullmatch(r"(?:[A-Za-z0-9_.-]+@)?[A-Za-z0-9_.-]+:[^:].*", value):
            return value
        raise ValueError("Unsupported origin transport.")
    return str((checkout / value).resolve())


def target_origin(directory, branch):
    checkout = Path(git(directory, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    ref = f"refs/heads/{branch}"
    git(checkout, "check-ref-format", ref)
    fetch, push = [git(checkout, "remote", "get-url", *flag, "--all", "origin").decode().splitlines()
                   for flag in ((), ("--push",))]
    if len(fetch) != 1 or len(push) != 1:
        raise ValueError("Configure exactly one fetch and push location for origin.")
    origin = remote_location(fetch[0], checkout)
    if origin != remote_location(push[0], checkout):
        raise ValueError("Origin fetch and push locations must match.")
    return checkout, ref, origin


def fetch_head(repository, origin, ref):
    git(repository, "fetch", "--no-tags", "--no-recurse-submodules", origin, f"+{ref}:refs/hybrid/remote")
    return git(repository, "rev-parse", "refs/hybrid/remote^{commit}").decode().strip()


def commit_candidate(repo, root, record, target, digest, paths):
    base = record["binding"]["base"]
    base_entries = snapshot(root / "base")
    entries = snapshot(target)
    if tree_hash(entries) != digest or not base_entries.keys() <= entries.keys():
        raise ValueError("The candidate no longer matches its verified snapshot.")
    changed = {path for path, (_, blob) in entries.items() if blob is not None and base_entries.get(path) != entries[path]}
    if not changed or not changed <= set(paths) or any(base_entries[path][0] != entries[path][0] for path in changed & base_entries.keys()):
        raise ValueError("The aggregate diff must contain only approved file changes.")
    with tempfile.TemporaryDirectory(prefix="index-", dir=root) as index:
        env = {"GIT_INDEX_FILE": str(Path(index) / "index")}
        git(repo, "read-tree", base, env=env)
        for path in sorted(changed):
            mode = "100755" if entries[path][0] & 0o111 else "100644"
            blob = git(repo, "hash-object", "-w", "--stdin", "--no-filters", data=(target / path).read_bytes()).strip()
            git(repo, "update-index", "-z", "--index-info", env=env,
                data=mode.encode() + b" " + blob + b"\t" + path.encode() + b"\0")
        tree = git(repo, "write-tree", env=env).decode().strip()
    timestamp = f"@{int(record['started_at'])} +0000"
    identity = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER")
                for key, value in (("NAME", "Hybrid Coder"), ("EMAIL", "hybrid-coder@localhost"), ("DATE", timestamp))}
    milestone = record["binding"]["milestone"]
    commit = git(repo, "commit-tree", tree, "-p", base, "--no-gpg-sign", env=identity,
                 data=f"Implement {milestone}\n".encode()).decode().strip()
    git(repo, "update-ref", f"refs/hybrid/candidates/{milestone}", commit)
    export_tree(repo, commit, root / "verified", 30)
    if tree_hash(snapshot(root / "verified")) != digest:
        raise ValueError("The committed tree differs from the candidate snapshot.")
    return commit


PRE_PUSH = b"""#!/usr/bin/python3
import os
import sys

lines = [line.split() for line in sys.stdin]
expected = [os.environ[key] for key in ('HYBRID_COMMIT', 'HYBRID_REF', 'HYBRID_BASE')]
if lines and (len(lines) != 1 or len(lines[0]) != 4 or lines[0][1:] != expected):
    sys.exit('Hybrid Coder refused an update outside the pinned revision and branch.')
"""


def publish_commit(repo, root, origin, ref, base, commit, lease):
    hooks = root / "push-hooks"
    hooks.mkdir(exist_ok=True)
    hook = hooks / "pre-push"
    artifact(hook, PRE_PUSH)
    hook.chmod(0o700)
    git(repo, "push", "--porcelain", "--no-follow-tags", "--recurse-submodules=no", origin, f"{commit}:{ref}",
        hooks=hooks, lease=lease, env={"HYBRID_BASE": base, "HYBRID_REF": ref, "HYBRID_COMMIT": commit})
