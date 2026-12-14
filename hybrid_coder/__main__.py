"""Run coding milestones and Hybrid Coder evaluations."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys

from .controller import trial
from .implement import implement, show_outcome, status
from .live_worker import access_hint
from .m2_batch import evaluate, review
from .plan_status import red
from .project001 import CHECKS, PROJECT, SCRIPTS
from .workspace import snapshot, tree_hash


def require(condition, message):
    if not condition:
        raise ValueError(message)


def scores(record, stage):
    return tuple(record["checks"][stage].get(check, {}).get("passed") for check in CHECKS)


def expect_review(record):
    require(scores(record, "baseline") == (8, 5), "Expected the pinned 8/8 and 5/10 baseline.")
    require(record["state"] == "IN_REVIEW" and scores(record, "candidate") == (8, 10),
            "Expected the scripted 8/8 and 10/10 repair to reach review.")


def demo(manifest, source_repo, root):
    ordinary = trial(manifest, source_repo, root / "repair", "ordinary", "repair")
    expect_review(ordinary)
    print("Original target: 8/8 original, 5/10 contract", flush=True)
    print("Scripted repair: 8/8 original, 10/10 contract, IN_REVIEW", flush=True)
    for script, outcome in (("malformed", "rejected"), ("out-of-scope", "rejected"), ("blocked", "worker_blocked")):
        run_dir = root / script
        record = trial(manifest, source_repo, run_dir, "ordinary", script)
        original = record["input"]["tree_sha256"]
        require(record["outcome"] == outcome and record["candidate_sha256"] == original
                and tree_hash(snapshot(run_dir / "base")) == original and not (run_dir / "candidate").exists()
                and not record["checks"]["candidate"], f"Expected {script} to leave the candidate intact.")
        print(f"{script}: {record['state']}, candidate intact", flush=True)

    run_dir = root / "interrupted"
    command = [sys.executable, "-B", "-m", "hybrid_coder", "run", "--manifest", str(manifest),
               "--source-repo", str(source_repo), "--run-dir", str(run_dir), "--condition", "guided", "--script", "repair"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        interrupted = False
        for line in process.stdout:
            if line.strip() == "Checking candidate vibe-001-contract":
                process.send_signal(signal.SIGINT)
                interrupted = True
            print(line, end="", flush=True)
        require(process.wait() == (130 if interrupted else 0), "Unexpected exit from the interruption trial.")

    with closing(sqlite3.connect(run_dir / "record.sqlite3")) as database:
        before = json.loads(database.execute("SELECT data FROM trial WHERE id = 1").fetchone()[0])
    if interrupted:
        require(before["state"] == "CHECKING" and scores(before, "baseline") == (8, 5)
                and list(before["checks"]["candidate"]) == ["vibe-001-original"]
                and before["attempts"][-1]["status"] == "interrupted", "Interruption lost a completed receipt.")
    resumed = trial(manifest, source_repo, run_dir, "guided", "repair")
    expect_review(resumed)
    expected_attempts = [
        ("baseline", "vibe-001-original", "passed"), ("baseline", "vibe-001-contract", "failed"),
        ("candidate", "vibe-001-original", "passed"), ("candidate", "vibe-001-contract", "interrupted"),
        ("candidate", "vibe-001-contract", "passed"),
    ]
    actual = [(a["stage"], a["check"], a["status"]) for a in resumed["attempts"]]
    require(resumed["submissions"] == 1 and actual == expected_attempts,
            "Recovery repeated work beyond the interrupted check.")
    require(before["checks"]["baseline"] == resumed["checks"]["baseline"]
            and before["checks"]["candidate"]["vibe-001-original"] == resumed["checks"]["candidate"]["vibe-001-original"],
            "Recovery changed a completed receipt.")
    require(ordinary["input"]["context_sha256"] == resumed["input"]["context_sha256"]
            and ordinary["input"]["prompt_sha256"] != resumed["input"]["prompt_sha256"],
            "Expected matched source and different prompt inputs.")
    repeated = trial(manifest, source_repo, run_dir, "guided", "repair")
    require(repeated == resumed, "Replaying a verified trial changed its record.")
    print("Resumed: 8/8 original, 10/10 contract, IN_REVIEW. Only the interrupted suite retried.")
    print(f"Replay reused all receipts. Reports in {root.resolve()}")


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, red(f"ERROR: {message}", sys.stderr) + "\n")


def main():
    parser = Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    smoke_command = commands.add_parser("smoke", help="Run the two-task example with the configured model and a fresh local Git remote.")
    smoke_command.add_argument("--brief", action="store_true", help="Plan and test the duration brief locally.")
    run = commands.add_parser("run", help="Start or resume one trial.")
    run.add_argument("--run-dir", required=True, type=Path)
    run.add_argument("--condition", choices=("ordinary", "guided"), default="ordinary")
    run.add_argument("--script", choices=SCRIPTS, default="repair")
    demonstration = commands.add_parser("demo", help="Run the M1 exit test with scripted controls.")
    demonstration.add_argument("--run-root", required=True, type=Path)
    live = commands.add_parser("live-eval", help="Run the frozen Qwen comparison and three-task CSV project.")
    live.add_argument("--source-repo", required=True, type=Path)
    live.add_argument("--run-root", required=True, type=Path)
    live.add_argument("--continue-config", type=Path, help="Optionally import the local Qwen address from Continue.")
    live.add_argument("--no-seed", action="store_true", help="Omit seeds when the provider does not support them.")
    decisions = commands.add_parser("review", help="Record independent accept/reject decisions for blinded diffs.")
    decisions.add_argument("--run-root", required=True, type=Path)
    decisions.add_argument("--decisions", required=True, type=Path)
    benchmark = commands.add_parser("replay", help="Run blind Project 003 controls, local development and scoring.")
    benchmark.add_argument("benchmark", choices=["setgo-m3"])
    benchmark.add_argument("--source-repo", type=Path, required=True)
    benchmark.add_argument("--run-root", type=Path, required=True)
    profile = commands.add_parser("profile", help="Create a targeted local Python brief profile from the target checkout.")
    profile.add_argument("--branch", default="main")
    profile.add_argument("--pattern", default="*.py", help="One Python pattern, e.g. src/app_*.py")
    planned = commands.add_parser("implement", help="Implement a pinned plan from the target checkout's origin.")
    planned.add_argument("--branch", required=True, help="Select one remote branch explicitly.")
    planned.add_argument("--milestone", help="Select or resume the named plan milestone.")
    planned.add_argument("--push", action="store_true", help="Authorize a normal fast-forward of the selected branch.")
    retry_help = "Retry a saved task that exhausted its budget on each launch (default: enabled)."
    planned.add_argument("--retry-blocked", action=argparse.BooleanOptionalAction, default=True, help=retry_help)
    saved = commands.add_parser("status", help="Read saved milestone progress and recovery guidance.")
    saved.add_argument("--branch", required=True, help="Select the target branch.")
    saved.add_argument("--milestone", help="Show the named saved milestone instead of the most recent one.")
    saved.add_argument("--effort", type=Path, help="Optional local JSON counts of frontier outputs and operator time.")
    starter = commands.add_parser("start", help="Update checkouts and launch the target plan using .env defaults.")
    mode = starter.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true",
                      help="Check .env, sandbox and live chat. Optionally validate the remote plan. Never launch or push.")
    mode.add_argument("--retry-blocked", action=argparse.BooleanOptionalAction, default=True, help=retry_help)
    starter.add_argument("repo_url", nargs="?", help="Target repository URL. Required for launch.")
    for command in (run, demonstration):
        command.add_argument("--source-repo", required=True, type=Path, help="Local Git repository with the pinned commit.")
        command.add_argument("--manifest", type=Path, default=PROJECT / "task.json")
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, interrupt)
    try:
        if args.command == "replay":
            from .replay import replay
            return replay(args.source_repo, args.run_root)
        if args.command == "profile":
            from .brief import create_profile
            print("Review scope and independent coverage in", create_profile(Path.cwd(), args.branch, pattern=args.pattern))
            return 0
        if args.command == "smoke":
            from .smoke import smoke
            return smoke(args.brief)
        if args.command == "start":
            from .start import start
            if not args.repo_url and not args.check:
                starter.error("Supply a target repository URL or use --check to test setup.")
            return start(args.repo_url, check=args.check, retry_blocked=args.retry_blocked)
        if args.command == "implement":
            return show_outcome(*implement(Path.cwd(), args.branch, args.milestone, args.push,
                                           retry_blocked=args.retry_blocked))
        if args.command == "status":
            return status(Path.cwd(), args.branch, args.milestone, effort=args.effort)
        if args.command == "live-eval":
            return evaluate(args.source_repo, args.run_root, args.continue_config, args.no_seed)
        if args.command == "review":
            review(args.run_root, args.decisions)
            return 0
        if args.command == "demo":
            demo(args.manifest, args.source_repo, args.run_root)
            return 0
        record = trial(args.manifest, args.source_repo, args.run_dir, args.condition, args.script)
        print(f"{record['state']} · {args.run_dir.resolve() / 'report.md'}", flush=True)
        if record["state"] == "IN_REVIEW":
            return 0
        return 2 if record["outcome"] in ("timeout", "verifier_error", "source_error") else 1
    except KeyboardInterrupt:
        if args.command == "smoke":
            print("Interrupted. Evidence stays in the printed directory. Another smoke run starts fresh.", file=sys.stderr)
        elif args.command == "implement":
            print(f"Interrupted. Run hybrid-coder status --branch {args.branch} or repeat the launch to resume.", file=sys.stderr)
        else:
            print("Interrupted. Repeat the run command with the same inputs to resume.", file=sys.stderr)
        return 130
    except (OSError, ValueError, sqlite3.Error, RecursionError) as exc:
        print(red(f"ERROR: {exc}", sys.stderr), file=sys.stderr)
        if hint := access_hint(str(exc)):
            print(hint, file=sys.stderr)
        return 2


if __name__ == "__main__":
    if sys.version_info < (3, 11) or os.name != "posix":
        raise SystemExit(red("Use Python 3.11+ on Linux or WSL2.", sys.stderr))
    raise SystemExit(main())
