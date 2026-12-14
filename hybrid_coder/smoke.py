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


EXAMPLE_FILES = (
    ".gitignore",
    ".hybrid/plan.json",
    ".hybrid/checks/convert.json",
    ".hybrid/checks/sum.json",
    ".hybrid/checks/release.json",
    "docs/durations.md",
)


def duration_pack():
    from .plan import fixture
    pack = []
    for name in ("convert", "sum", "release"):
        group = fixture(ROOT / "examples/python-milestone", f".hybrid/checks/{name}.json")
        for case in group["cases"]:
            criterion = "A3" if case["exit"] else "A1" if name == "convert" else "A2"
            pack.append(dict(fixture=dict(group, cases=[case]), covers=[criterion]))
    if len(pack) != 11:
        raise ValueError("Expected eleven independent duration cases.")
    return pack


def smoke(brief=False):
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
    example = ROOT / ("examples/brief-milestone" if brief else "examples/python-milestone")
    files = (".hybrid/brief.md",) if brief else EXAMPLE_FILES
    for path in files:
        source = example / path
        if source.resolve() != source or not source.is_file():
            raise ValueError(f"Missing or unsafe smoke fixture {path}.")
        (checkout / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, checkout / path)
    git(root, "init", "--bare", "--template=", "--initial-branch=main", str(remote))
    git(checkout, "init", "--template=", "--initial-branch=main")
    git(checkout, "remote", "add", "origin", str(remote))
    git(checkout, "add", "--", *files)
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
    if brief:
        from .brief import create_profile
        os.environ["XDG_CONFIG_HOME"] = str(root / "config")
        create_profile(checkout, "main", checks=duration_pack(), review="mechanical")
    run, row = implement(checkout, "main", None, True)
    if show_outcome(run, row):
        print(
            f"Smoke stopped. Inspect {run / 'report.md'} and {checkout / STATE}. "
            "The resume instructions apply to persistent projects. Another smoke starts fresh."
        )
        return 1
    if brief and sum(r["passed"] for g, r in row["final_checks"].items() if g.startswith("pack-")) != 11:
        raise ValueError("Incomplete independent gate.")
    head = git(remote, "rev-parse", "main").decode().strip()
    paths = set(git(remote, "diff", "--name-only", "main^", "main").decode().splitlines())
    if (
        row["state"] != "PUBLISHED"
        or head != row["commit"]
        or git(remote, "rev-parse", "main^").decode().strip() != row["binding"]["base"]
        or row["publication"]["attempts"] != 1
        or not {"duration.py", "total_duration.py", row["notes"]} <= paths
        or (not brief and len(paths) != 3)
        or any(p != row["notes"] and ("/" in p or not p.endswith(".py")) for p in paths)
        or git(checkout, "status", "--porcelain")
        or "Next up · Frontier" not in (checkout / STATE).read_text(encoding="utf-8")
    ):
        raise ValueError("The local publication or handoff did not match the verified run.")

    def unexpected_worker():
        raise ValueError("Replaying a published milestone attempted another model call.")

    log = checkout / LOG
    before = log.read_bytes() if log.exists() else b""
    git(checkout, "pull", "--ff-only", "origin", "main")
    _, replay = implement(checkout, "main", None, True, unexpected_worker)
    if (
        replay != row
        or git(remote, "rev-parse", "main").decode().strip() != head
        or git(checkout, "rev-parse", "HEAD").decode().strip() != head
        or git(checkout, "status", "--porcelain")
        or (log.read_bytes() if log.exists() else b"") != before
    ):
        raise ValueError("Replay changed the saved result or remote revision.")
    print(f"Diagnostics · {log}" if log.exists() else "No diagnostic events recorded.")
    print(f"Behavior notes · {run / 'verified' / row['notes']}")
    print("Smoke passed. Local push confirmed. Replay reused the result with no new model call.")
    return 0
