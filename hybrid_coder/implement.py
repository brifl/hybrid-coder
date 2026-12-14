"""Run a remote-pinned milestone and publish its verified commit when authorized."""

from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

from .brief import BRIEF, identity, select_id
from .controller import Journal, artifact
from .live_worker import LiveWorker, WorkerError, settings
from .m2 import advance_tasks, check_snapshot, current_candidate, safe_run_dir
from .m2_batch import lock
from .plan import (CODER_GUIDE, LIMITS, PLAN_FILE, VERIFIER, identifier, load_plan, prompt_for,
                   run_checks, validate_receipt)
from .plan_git import GitError, commit_candidate, fetch_head, git, publish_commit, target_origin
from .plan_recovery import LEGACY_LIMITS, expired_on_resume, recover, refresh_diagnostic, retryable
from .plan_status import save_report, summarize
from .project001 import sha
from .progress import track_run
from .quality import QualityError, check_tool
from .release import prepare_release
from .sandbox import run_isolated
from .workspace import candidate_diff, export_tree, snapshot, tree_hash


def read_record(root):
    database = root / "record.sqlite3"
    if not database.is_file():
        return None
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='trial'").fetchone():
            return None
        row = db.execute("SELECT data FROM trial WHERE id=1").fetchone()
        return json.loads(row[0]) if row else None


def milestone_for(repo, state, head, selected):
    if selected is not None:
        return identifier(selected)
    if git(repo, "ls-tree", head, "--", BRIEF):
        return select_id(repo, head)
    active = state / "active-milestone"
    if active.is_file():
        last = identifier(active.read_text(encoding="utf-8").strip())
        previous = read_record(state / last)
        if previous and previous["binding"].get("mode") == "brief" and git(repo, "ls-tree", head, "--", PLAN_FILE):
            return select_id(repo, head)
        if previous and (previous.get("state") != "PUBLISHED" or previous.get("commit") == head):
            return last
    return select_id(repo, head)


def binding_for(base, plan, origin_key, ref):
    return {"base": base, "milestone": plan.milestone, "origin": origin_key, "branch": ref,
            "limits": LIMITS, "actor": os.getuid(), "write_paths": getattr(plan, "write_paths", []),
            "controller": {path.name: sha(path.read_bytes()) for path in Path(__file__).parent.glob("*.py")},
            "response_sha256": sha(CODER_GUIDE.read_bytes())}


def open_journal(database, binding, previous, root):
    # A setup failure can be fixed by updating the controller itself. No work
    # from an older controller may be reused after a submission or check.
    if (previous and previous["state"] == "ENVIRONMENT_BLOCKED" and previous["binding"] != binding
            and not previous["submissions"] and not previous["attempts"] and not previous.get("tasks_done")
            and not any(previous["checks"].values()) and not previous.get("worker") and not previous.get("commit")
            and previous["binding"]["limits"] in (LEGACY_LIMITS, binding["limits"])
            and previous["binding"] | {"controller": binding["controller"], "limits": binding["limits"],
                                       "response_sha256": binding["response_sha256"]} == binding):
        check_snapshot(root / "base", previous["base_sha256"])
        journal = Journal(database, previous["binding"])
        journal.data["binding"] = binding
        print("Retrying setup with the updated controller. No submissions to repeat.", flush=True)
        return journal
    return Journal(database, binding)


def ready_worker(journal, stack, factory):
    worker = None

    def get():
        nonlocal worker
        if worker is None:
            print("Checking model access (/models)", flush=True)
            worker = factory()
            existing = journal.data.get("worker")
            if existing is not None and existing != worker.identity:
                raise ValueError("Resume with the same model and endpoint settings.")
            digest = worker.identity["origin_digest"]
            worker.endpoint_lease = stack.enter_context(lock(Path.home() / ".cache/hybrid-coder/leases" / digest))
            journal.data["worker"] = worker.identity
            journal.save()
        return worker

    return get


def run_milestone(journal, plan, repo, root, worker, lease):
    record = journal.data
    if record["state"] in ("PUBLISHED", "BLOCKED") or record.get("verified"):
        return
    check_snapshot(root / "base", record["base_sha256"])
    current, digest = current_candidate(record, root)
    check_snapshot(current, digest)
    refresh_diagnostic(journal, plan, current, digest)
    if record["state"] == "BLOCKED":
        return
    advance_tasks(journal, root, plan.tasks, worker, None, LIMITS, lease,
                  lambda task, source, feedback: prompt_for(plan, task, source, feedback),
                  lambda target, tree, groups, results, deadline:
                  run_checks(journal, plan, target, tree, groups, results, deadline), allow_create=True,
                  on_verified=lambda task: print(f"Verified task {task.id}", flush=True))

    candidate, digest = current_candidate(record, root)
    if candidate != root / "base":
        check_snapshot(candidate, digest)
        artifact(root / "candidate.diff", candidate_diff(root / "base", candidate, plan.write_paths))
    if record["state"] == "BLOCKED":
        return
    if "commit" not in record:
        record["state"] = "FORMATTING"
        journal.save()
        print("Preparing implementation notes, linting and formatting changed files", flush=True)
        try:
            release, digest = prepare_release(root, record, plan, candidate, digest)
        except QualityError as error:
            journal.block("quality", str(error))
            return
        paths = [*plan.write_paths, plan.notes_path]
        commit = commit_candidate(repo, root, record, release, digest, paths)
        record.update(commit=commit, final_sha256=digest, final_started_at=time.time(), state="IN_REVIEW")
        journal.save()
    result = record.setdefault("final_checks", {})
    target = root / "verified"
    check_snapshot(target, record["final_sha256"])
    artifact(root / "candidate.diff", candidate_diff(root / "base", target, [*plan.write_paths, plan.notes_path]))
    if not run_checks(journal, plan, target, record["final_sha256"], plan.checks, result,
                      record["final_started_at"] + LIMITS["elapsed_seconds"]):
        return
    if failed := next((failure for receipt in result.values() for failure in receipt["failures"]), None):
        record["first_final_failure"] = failed
        journal.block("final_checks", f"Final check failed at {failed['case'].split(' with args', 1)[0]}.")
        return
    record.update(verified=True, verified_at=time.time(), state="IN_REVIEW" if plan.review == "targeted" else "VERIFIED",
                  outcome="review_required" if plan.review == "targeted" else "checks_passed")
    journal.save()


def validate_publication(row, plan, repo, root):
    """Reconcile saved evidence with the Git object even on a later --push."""
    digest = row["final_sha256"]
    results = row.get("final_checks", {})
    if set(results) != set(plan.checks) or row["tasks_done"] != [task.id for task in plan.tasks]:
        raise ValueError("Cannot publish an incomplete milestone.")
    for group, receipt in results.items():
        validate_receipt(group, plan.checks[group], digest, receipt)
        if receipt["status"] != "passed":
            raise ValueError("Cannot publish a failed milestone.")
    check_snapshot(root / "verified", digest)
    ref = f"refs/hybrid/candidates/{plan.milestone}"
    if git(repo, "rev-parse", ref).decode().strip() != row["commit"]:
        raise ValueError("Saved commit differs from the verified candidate reference.")
    export_tree(repo, row["commit"], root / "verified", 60)


def publish(journal, repo, root, origin, ref, lease):
    row = journal.data
    commit, base = row["commit"], row["binding"]["base"]
    if git(repo, "rev-parse", f"{commit}^1").decode().strip() != base:
        raise ValueError("Verified commit does not descend directly from the pinned base.")
    current = fetch_head(repo, origin, ref)
    if current != base and current != commit:
        row.update(state="REMOTE_MOVED", outcome="remote_moved", remote_head=current)
        journal.save()
        return
    publication = row.setdefault("publication", {"attempts": 0})
    if current != commit:
        publication.pop("detail", None)
        publication.update(state="pending", attempts=publication["attempts"] + 1, authorized_by=os.getuid())
        journal.save()
        try:
            publish_commit(repo, root, origin, ref, base, commit, lease)
        except GitError as error:
            publication["detail"] = str(error)
            journal.save()
        current = fetch_head(repo, origin, ref)
    if current == commit:
        publication.update(state="confirmed", confirmed_at=time.time())
        row.update(state="PUBLISHED", outcome="published", remote_head=current)
    elif current != base:
        row.update(state="REMOTE_MOVED", outcome="remote_moved", remote_head=current)
    else:
        row.update(state="PUSH_BLOCKED", outcome="push_not_confirmed", remote_head=current)
    journal.save()


def branch_state(directory, branch):
    checkout, ref, origin = target_origin(directory, branch)
    key = identity(origin, ref)
    state_home = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    return safe_run_dir(state_home / "hybrid-coder/implement" / key, checkout), key, ref, origin


def status(directory, branch, milestone, *, effort=None):
    state, _, _, _ = branch_state(directory, branch)
    active = state / "active-milestone"
    if milestone is None and not active.is_file():
        print(f"No saved milestone for {branch}. Launch with hybrid-coder implement --branch {branch}.")
        return 1
    selected = identifier(milestone if milestone is not None else active.read_text(encoding="utf-8").strip())
    root = state / selected
    if not (record := read_record(root)):
        print(f"No saved milestone {selected} for {branch}.")
        return 1
    print(summarize(root, record, terminal=sys.stdout), end="")
    if effort:
        from .plan_status import manual_effort
        print(manual_effort(effort))
    return 0


def check_environment(target):
    try:
        result = run_isolated(target, VERIFIER, ["--preflight"], 5, hide_plan=True)
    except (OSError, ValueError) as error:
        raise WorkerError(f"Sandbox preflight failed. {error}") from error
    if result != (0, b"sandbox ready\n", ""):
        raise WorkerError("Sandbox preflight failed. Check Bubblewrap, prlimit, and user namespace support in WSL.")


def implement(directory, branch, milestone, authorize_push, worker_factory=None, *, retry_blocked=True):
    state, key, ref, origin = branch_state(directory, branch)
    with lock(state / "run.lock") as lease, track_run(directory, branch) as progress, ExitStack() as resources:
        repo = state / "objects.git"
        if not (repo / "HEAD").is_file():
            git(state, "init", "--bare", "--template=", "objects.git")
        try:
            head = fetch_head(repo, origin, ref)
        except GitError as error:
            raise ValueError(f"Could not read origin/{branch}. Confirm that the branch exists and Git access works.") from error
        selected = milestone_for(repo, state, head, milestone)
        root = state / selected
        root.mkdir(mode=0o700, exist_ok=True)
        previous = read_record(root)
        progress.resume(previous)
        base = previous["binding"]["base"] if previous else head
        if git(repo, "ls-tree", base, "--", BRIEF):
            from .brief_execute import launch
            return launch(root, repo, key, ref, origin, head, base, previous, progress,
                          resources, lease, worker_factory, authorize_push)
        if previous and previous.get("state") == "PUBLISHED":
            if head != previous["commit"]:
                raise ValueError("The remote moved after publication. Keep the published result and use a new milestone ID.")
            return save_report(root, previous)
        # Only a new launch can renew a deadline. Never loop on a timeout.
        recovering = retry_blocked and previous is not None and (retryable(previous) or expired_on_resume(previous))
        if recovering:
            if head != base:
                raise ValueError("The remote moved. Saved work is preserved. Use a new milestone ID on the current base.")
            # Compare the saved export with the selected Git revision before reusing work.
            export_tree(repo, base, root / "base", 60)
        elif previous and previous.get("state") == "BLOCKED":
            return save_report(root, previous)
        # A verified run skips run_milestone. Check the pinned plan before
        # reading the review policy even when only publication remains.
        if previous and "base_sha256" in previous:
            check_snapshot(root / "base", previous["base_sha256"])
        elif not previous:
            export_tree(repo, base, root / "base", 60)
        plan = load_plan(root / "base", pinned=True)
        if plan.milestone != selected:
            raise ValueError("Requested milestone is absent from the selected remote revision.")
        if (root / "base" / plan.notes_path).exists():
            raise ValueError(f"Plan {plan.milestone} already has implementation notes. Prepare a fresh milestone ID.")
        database = resources.enter_context(closing(sqlite3.connect(root / "record.sqlite3")))
        binding = binding_for(base, plan, key, ref)
        upgrade = (previous and previous["attempts"] and previous["state"] != "PUBLISHED"
                   and previous["state"] in ("RUNNING", "CHECKING", "FORMATTING", "IN_REVIEW", "ENVIRONMENT_BLOCKED", "VERIFIED", "PUSH_BLOCKED")
                   and previous["binding"]["controller"] != binding["controller"] and head == base)
        if recovering or upgrade:
            journal = recover(database, binding, previous, root, plan, upgrade_only=not recovering)
        else:
            journal = open_journal(database, binding, previous, root)
        journal.after_save = progress.update
        row = journal.data
        artifact(state / "active-milestone", (selected + "\n").encode())
        row.setdefault("tasks", [task.id for task in plan.tasks])
        counts = {name: len(check["cases"]) for name, check in plan.checks.items()}
        row["final_count"] = sum(counts.values())
        row["task_counts"] = {task.id: sum(counts[name] for name in task.checks) for task in plan.tasks}
        if "base_sha256" not in row:
            row["base_sha256"] = tree_hash(snapshot(root / "base"))
        row["push_requested"] = authorize_push
        row["remote_head"] = head
        row.pop("interrupted", None)
        if row["state"] in ("REMOTE_MOVED", "ENVIRONMENT_BLOCKED", "PUSH_BLOCKED"):
            row["state"] = "VERIFIED" if row.get("verified") else "RUNNING"
            row.pop("reason", None)
        journal.save()
        resources.callback(save_report, root, row)
        if head != base and not (row.get("verified") and head == row.get("commit")):
            row.update(state="REMOTE_MOVED", outcome="remote_moved", remote_head=head)
            journal.save()
            return root, row
        if previous:
            print(f"Resuming {selected} · {len(row.get('tasks_done', []))}/{len(plan.tasks)} tasks verified", flush=True)
        get_worker = ready_worker(journal, resources, worker_factory or (
            lambda: LiveWorker(settings(), max_tokens=LIMITS["max_tokens"])))
        try:
            if not row.get("verified"):
                check_environment(root / "base")
                check_tool()
            run_milestone(journal, plan, repo, root, get_worker, lease)
            if row.get("verified") and plan.review == "mechanical" and authorize_push:
                validate_publication(row, plan, repo, root)
                try:
                    publish(journal, repo, root, origin, ref, lease)
                except GitError as error:
                    row.update(state="PUSH_BLOCKED", outcome="push_not_confirmed", reason=str(error))
                    journal.save()
        except WorkerError as error:
            row.update(state="ENVIRONMENT_BLOCKED", outcome="environment", reason=str(error))
            journal.save()
        except KeyboardInterrupt:
            row["interrupted"] = True
            journal.save()
            raise
        return root, row


def show_outcome(root, row):
    print(summarize(root, row, terminal=sys.stdout), end="")
    print(f"Report: {root / 'report.md'}")
    return 0 if row["state"] in ("PUBLISHED", "VERIFIED") else 1
