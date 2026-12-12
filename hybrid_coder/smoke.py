"""Exercise the actual plan workflow against the bundled example and a private file remote."""

import os
from pathlib import Path
import shutil
import tempfile

from .implement import implement, show_outcome
from .plan_git import git
from .progress import LOG, STATE
from .project001 import ROOT
from .start import load_env


def smoke():
    load_env(ROOT / ".env")
    # This subcommand runs in its own CLI process. Only local Git transports are allowed.
    os.environ["GIT_ALLOW_PROTOCOL"] = "file"
    os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
    os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
    os.environ.pop("GITHUB_TOKEN", None)
    root = Path(tempfile.mkdtemp(prefix="hybrid-smoke-")).resolve()
    os.environ["XDG_STATE_HOME"] = str(root / "state")
    checkout, remote = root / "example", root / "remote.git"
    print(f"Local example and evidence · {root}", flush=True)
    print(f"Follow progress · {checkout / STATE}", flush=True)
    shutil.copytree(ROOT / "examples/python-milestone", checkout)
    git(root, "init", "--bare", "--template=", "--initial-branch=main", str(remote))
    git(checkout, "init", "--template=", "--initial-branch=main")
    git(checkout, "remote", "add", "origin", str(remote))
    git(
        checkout,
        "add",
        "--",
        ".gitignore",
        ".hybrid/plan.json",
        ".hybrid/checks",
        "docs/durations.md",
    )
    git(
        checkout,
        "-c",
        "user.name=Hybrid Coder",
        "-c",
        "user.email=example@localhost",
        "commit",
        "--no-gpg-sign",
        "-m",
        "Prepare the duration example",
    )
    git(checkout, "push", "origin", "main")
    run, row = implement(checkout, "main", None, True)
    if show_outcome(run, row):
        return 1
    head = git(remote, "rev-parse", "main").decode().strip()
    paths = set(git(remote, "ls-tree", "-r", "--name-only", "main").decode().splitlines())
    if (
        row["state"] != "PUBLISHED"
        or head != row["commit"]
        or not {"duration.py", "total_duration.py", row["notes"]} <= paths
        or paths.intersection({LOG, STATE})
        or git(checkout, "status", "--porcelain")
        or "Next up · Frontier" not in (checkout / STATE).read_text(encoding="utf-8")
    ):
        raise ValueError("The local publication or handoff did not match the verified run.")

    def unexpected_worker():
        raise ValueError("Replaying a published milestone attempted another model call.")

    _, replay = implement(checkout, "main", None, True, unexpected_worker)
    if replay != row or git(remote, "rev-parse", "main").decode().strip() != head:
        raise ValueError("Replay changed the saved result or remote revision.")
    print(f"Behavior notes · {run / 'verified' / row['notes']}")
    print("Smoke passed. Local push confirmed. Replay reused the result with no new model call.")
    return 0
