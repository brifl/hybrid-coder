"""Run a remote-pinned milestone and publish its verified commit when authorized."""

from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import sqlite3
import time

from .controller import Journal, artifact
from .live_worker import LiveWorker, settings
from .m2 import advance_tasks, check_snapshot, current_candidate, safe_run_dir
from .m2_batch import lock
from .plan import LIMITS, PLAN_FILE, identifier, load_plan, prompt_for, run_checks
from .plan_git import GitError, commit_candidate, fetch_head, git, publish_commit, target_origin
from .project001 import PROJECT, sha, unique_keys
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
    active = state / "active-milestone"
    if active.is_file():
        last = identifier(active.read_text(encoding="utf-8").strip())
        previous = read_record(state / last)
        if previous and (previous.get("state") != "PUBLISHED" or previous.get("commit") == head):
            return last
    content = json.loads(git(repo, "show", f"{head}:{PLAN_FILE}"), object_pairs_hook=unique_keys)
    if not isinstance(content, dict):
        raise ValueError("Expected a plan object at the selected revision.")
    return identifier(content.get("milestone"))


def binding_for(base, plan, origin_key, ref):
    return {"base": base, "milestone": plan.milestone, "origin": origin_key, "branch": ref,
            "limits": LIMITS, "actor": os.getuid(), "write_paths": plan.write_paths,
            "controller": {path.name: sha(path.read_bytes()) for path in Path(__file__).parent.glob("*.py")},
            "response_sha256": sha((PROJECT / "response.md").read_bytes())}


def ready_worker(journal, stack, factory):
    worker = None

    def get():
        nonlocal worker
        if worker is None:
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
    advance_tasks(journal, root, plan.tasks, worker, None, LIMITS, lease,
                  lambda task, source, feedback: prompt_for(plan, task, source, feedback),
                  lambda target, tree, groups, results, deadline:
                  run_checks(journal, plan, target, tree, groups, results, deadline), allow_create=True)

    candidate, digest = current_candidate(record, root)
    if candidate != root / "base":
        check_snapshot(candidate, digest)
        artifact(root / "candidate.diff", candidate_diff(root / "base", candidate, plan.write_paths))
    if record["state"] == "BLOCKED":
        return
    if "commit" not in record:
        commit = commit_candidate(repo, root, record, candidate, digest, plan.write_paths)
        record.update(commit=commit, final_sha256=digest, final_started_at=time.time())
        journal.save()
    result = record.setdefault("final_checks", {})
    target = root / "verified"
    check_snapshot(target, record["final_sha256"])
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


def implement(directory, branch, milestone, authorize_push, worker_factory=None):
    checkout, ref, origin = target_origin(directory, branch)
    key = sha(json.dumps([origin, ref]).encode())
    state_home = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    state = safe_run_dir(state_home / "hybrid-coder/implement" / key, checkout)
    with lock(state / "run.lock") as lease, ExitStack() as resources:
        repo = state / "objects.git"
        if not (repo / "HEAD").is_file():
            git(state, "init", "--bare", "--template=", "objects.git")
        head = fetch_head(repo, origin, ref)
        selected = milestone_for(repo, state, head, milestone)
        root = state / selected
        root.mkdir(mode=0o700, exist_ok=True)
        previous = read_record(root)
        base = previous["binding"]["base"] if previous else head
        if previous and previous.get("state") == "PUBLISHED":
            return root, previous
        if previous and previous.get("state") == "BLOCKED":
            return root, previous
        if not previous:
            export_tree(repo, base, root / "base", 60)
        plan = load_plan(root / "base")
        if plan.milestone != selected:
            raise ValueError("Requested milestone is absent from the selected remote revision.")
        database = resources.enter_context(closing(sqlite3.connect(root / "record.sqlite3")))
        journal = Journal(database, binding_for(base, plan, key, ref))
        row = journal.data
        artifact(state / "active-milestone", (selected + "\n").encode())
        if "base_sha256" not in row:
            row["base_sha256"] = tree_hash(snapshot(root / "base"))
            journal.save()
        if head != base and not (row.get("verified") and head == row.get("commit")):
            row.update(state="REMOTE_MOVED", outcome="remote_moved", remote_head=head)
            journal.save()
            return root, row
        if row["state"] == "REMOTE_MOVED":
            row["state"] = "VERIFIED" if row.get("verified") else "RUNNING"
            journal.save()
        get_worker = ready_worker(journal, resources, worker_factory or (lambda: LiveWorker(settings())))
        run_milestone(journal, plan, repo, root, get_worker, lease)
        if row.get("verified") and plan.review == "mechanical" and authorize_push:
            check_snapshot(root / "verified", row["final_sha256"])
            publish(journal, repo, root, origin, ref, lease)
        return root, row


def show_outcome(root, row):
    print(f"{row['state']} · milestone {row['binding']['milestone']} · {row['submissions']} submissions")
    print(f"Run records: {root}")
    if commit := row.get("commit"):
        print(f"Candidate: {commit}")
    messages = {"VERIFIED": "Use --push to authorize publication of this verified commit.",
                "IN_REVIEW": "The pinned plan requires independent review.",
                "REMOTE_MOVED": "The selected remote branch changed from the pinned base.",
                "PUSH_BLOCKED": "The push could not be confirmed. Repeat after checking Git access."}
    if message := messages.get(row["state"], row.get("reason")):
        print(message)
    return 0 if row["state"] in ("PUBLISHED", "VERIFIED") else 1
