"""Bounded worker jobs with durable replies and sandboxed verification."""

from contextlib import closing
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from .controller import Journal, artifact
from .live_worker import LiveWorker, WorkerError, completion, truncated
from .m2_profiles import CSV, CSV_VERIFIER, VIBE, expected_baseline, verify, worker_prompt
from .plan_feedback import check_score, failure_pattern
from .project001 import PROJECT, ROOT, VERIFIER, load_manifest, sha
from .quality import QualityError, clean_text
from .workspace import (InvalidAnchor, ScopeError, UnchangedEdit, apply_edits, candidate_diff, decode_response, export_base,
                        snapshot, tree_hash, unwrap_json)


MAX_PROMPT_BYTES = 56_000


def safe_run_dir(directory, source=None):
    path = directory.resolve()
    protected = (ROOT, source.resolve()) if source is not None else (ROOT,)
    if any(path.is_relative_to(p) or p.is_relative_to(path) for p in protected):
        raise ValueError("The run must be outside the controller and source checkouts.")
    return path


def current_candidate(record, root):
    for attempt in reversed(record["attempts"]):
        if "candidate_sha256" in attempt:
            return root / f"attempt-{attempt['number']:02d}" / "candidate", attempt["candidate_sha256"]
    return root / "base", record["base_sha256"]


def check_snapshot(path, digest):
    entries = snapshot(path)
    if tree_hash(entries) != digest:
        raise ValueError(f"Saved snapshot changed: {path.name}. Use a fresh run directory.")
    return entries


def run_groups(journal, profile, target, digest, groups, results, deadline):
    verifier = VERIFIER if profile == "vibe" else CSV_VERIFIER
    for group, count in groups:
        if group in results:
            continue
        available = deadline - time.time()
        if available <= 0:
            journal.block("trial_timeout", "Time budget expired before verification.")
            return False
        journal.data["state"] = "CHECKING"
        journal.save()
        check_snapshot(target, digest)
        if sha(verifier.read_bytes()) != journal.data["binding"]["verifier_sha256"]:
            raise ValueError("The independent verifier changed during the run.")
        print(f"Checking {target.parent.name}/{target.name} {group}", flush=True)
        result = verify(profile, target, group, count, min(60, available))
        check_snapshot(target, digest)
        if sha(verifier.read_bytes()) != journal.data["binding"]["verifier_sha256"]:
            raise ValueError("The independent verifier changed during the check.")
        results[group] = {**result, "candidate_sha256": digest}
        if result["status"] in ("timeout", "verifier_error"):
            journal.block(f"check_{result['status']}", f"{group} could not provide valid check evidence.")
            return False
        journal.save()
    return True


def reject(journal, attempt, cause, detail):
    attempt.update(status="rejected", ended_at=time.time(), feedback={"case": cause,
                   "expected": "a scoped JSON edit matching the current source", "observed": detail[:500]})
    journal.save()


def apply_reply(journal, attempt, directory, root, approved, allow_create, *, milestone_mode=False):
    response = directory / "reply.json"
    if not response.is_file():
        attempt.update(status="request_uncertain", ended_at=time.time())
        journal.block("request_uncertain", "An authorized generation was interrupted without a durable reply.")
        return
    raw = response.read_bytes()
    if "reply_sha256" in attempt and attempt["reply_sha256"] != sha(raw):
        raise ValueError("Saved worker reply changed.")
    result, proposal = completion(json.loads(raw))
    attempt.update(reply_sha256=sha(raw), transport=result)
    journal.save()
    if (attempt.get("direct_json") and result["status"] == "access_error"
            and result["detail"] in ("/chat/completions returned HTTP 400.", "/chat/completions returned HTTP 422.")):
        # The provider may reject optional Qwen controls. Record this call
        # before falling back within the existing retry budget.
        attempt["options_rejected"] = True
        reject(journal, attempt, "invalid completion", result["detail"])
        print("Server rejected the JSON request. Using standard model settings for this run.", flush=True)
        return
    if result["status"] in ("timeout", "access_error", "request_uncertain"):
        attempt.update(status=result["status"], ended_at=time.time())
        journal.block(result["status"], result["detail"])
        return
    if result["status"] == "invalid_reply":
        if milestone_mode and truncated(attempt):
            print("Output token limit reached. No edit applied.", flush=True)
        reject(journal, attempt, "invalid completion", result["detail"])
        return
    source = root / attempt["source"]
    entries = check_snapshot(source, attempt["source_sha256"])
    if milestone_mode:
        unwrapped = unwrap_json(proposal)
        if unwrapped != proposal:
            attempt["json_fence"] = True
            proposal = unwrapped
    # Revalidate a pre-documentation receipt using its original response schema.
    # Newly generated plan replies always need a behavior note.
    legacy = attempt.get("pre_notes_reply") or any(
        r.get("reused_reply") == attempt["number"] for r in journal.data.get("recoveries", []))
    try:
        reply = decode_response(proposal, approved, approved if allow_create else (),
                                milestone=milestone_mode and not legacy)
    except ScopeError:
        attempt.update(status="out_of_scope", ended_at=time.time())
        journal.block("out_of_scope", "Worker requested a path outside the task scope.")
        return
    except ValueError as exc:
        detail = str(exc)
        error = exc.__cause__
        if milestone_mode and isinstance(error, json.JSONDecodeError):
            detail += f" {error.msg} at line {error.lineno}, column {error.colno}."
        reject(journal, attempt, "invalid edit response", detail)
        return
    if reply["kind"] == "blocked":
        attempt.update(status="worker_blocked", ended_at=time.time(), blocker=reply)
        journal.block("worker_blocked", "Worker returned a blocker. See the local reply for its question.")
        return
    if milestone_mode and not legacy:
        attempt["documentation"] = reply["documentation"]
        if "confusion" in reply:
            attempt["confusion"] = reply["confusion"]
    changed = []

    def validate(path, data):
        clean_text(path, data)
        changed.append(path)

    try:
        digest = apply_edits(source, entries, directory / "candidate", reply["edits"],
                             validate=validate if milestone_mode else None)
    except QualityError as exc:
        reject(journal, attempt, "quality", str(exc))
        return
    except WorkerError:
        raise
    except ValueError as exc:
        if milestone_mode and isinstance(exc, InvalidAnchor):
            reject(journal, attempt, "invalid edit anchor", exc.detail)
            print(f"{exc.detail} No edit applied. Using the formatting retry budget.", flush=True)
            return
        if milestone_mode and isinstance(exc, UnchangedEdit):
            reject(journal, attempt, "unchanged edit",
                   "No source changed. Return only edits where after actually differs from before.")
            print("Unchanged edit. Keeping the candidate and using the formatting retry budget.", flush=True)
            return
        reject(journal, attempt, "edit application", str(exc))
        return
    if milestone_mode:
        attempt["files"] = sorted(changed)
    attempt.update(status="checking", candidate_sha256=digest, checks={})
    journal.save()


def advance(journal, root, profile, tasks, worker, seed, limits, lease):
    record = journal.data
    if record["state"] in ("IN_REVIEW", "BLOCKED"):
        return
    condition = record["binding"]["condition"]
    if profile == "vibe":
        deadline = record["started_at"] + limits["elapsed_seconds"]
        baseline = record["checks"]["baseline"]
        if not run_groups(journal, profile, root / "base", record["base_sha256"], VIBE[0].checks,
                          baseline, deadline):
            return
        if not expected_baseline(baseline):
            journal.block("unexpected_baseline", "Pinned baseline differed from the expected counts or failure cases.")
            return

    advance_tasks(journal, root, tasks, lambda: worker, seed, limits, lease,
                  lambda task, source, feedback: worker_prompt(profile, task, source, condition, feedback),
                  lambda target, digest, checks, results, deadline:
                  run_groups(journal, profile, target, digest, checks, results, deadline),
                  allow_create=profile == "csv", started_at=record["started_at"] if profile == "vibe" else None)


def format_failure(attempt):
    return (attempt["status"] == "rejected"
            and attempt["feedback"]["case"] in ("invalid completion", "invalid edit response",
                                                "invalid edit anchor", "unchanged edit"))


def repair_feedback(attempts, diagnostics, remaining):
    last = attempts[-1]
    failure = next((a for a in reversed(attempts) if a["status"] == "failed"), None)
    if failure:
        feedback = {**diagnostics.get(str(failure["number"]), failure["feedback"]),
                    "pattern": failure_pattern(attempts),
                    "progress": f"{check_score(failure)}. Implementation attempts left in this round: {remaining}."}
    else:
        feedback = last["feedback"]
    if last["status"] == "rejected":
        # A rejected proposal did not change the candidate. Keep the failing
        # check visible even after a formatting or anchor error.
        feedback = {**feedback, "rejection": last["feedback"]["case"]}
        if failure:
            feedback = {**feedback, "observed": (feedback["observed"] + "\nLast proposal rejected. "
                                                + last["feedback"]["observed"] + " Return one JSON object.")}
        if truncated(last):
            feedback = {**feedback, "observed": feedback["observed"] + (
                "\nReturn the JSON edit directly. For existing files use short unique before/after edits. "
                "Keep working code intact. For absent files give a concise complete implementation.")}
    return feedback


def generation_options(worker, attempts, repairing):
    if not isinstance(worker, LiveWorker) or "qwen" not in worker.identity["model"].lower():
        return {}
    if any(a.get("options_rejected") for a in attempts):
        return {}
    if repairing or any(truncated(a) for a in attempts):
        return {"direct_json": True}
    return {}


def task_window(record, task_id):
    """First chargeable call and start time of this task's current round."""
    for entry in reversed(record.get("recoveries", [])):
        if entry["task"] == task_id:
            return entry["first_attempt"], entry["started_at"]
    for attempt in record["attempts"]:
        if attempt["task"] == task_id:
            return attempt["number"], attempt["started_at"]
    return len(record["attempts"]) + 1, None


def advance_tasks(journal, root, tasks, worker, seed, limits, lease, prompt_for, checks_for, *,
                  allow_create, started_at=None, initial_feedback=None, on_verified=None, local=None):
    record = journal.data
    if record["state"] == "BLOCKED":
        return
    finished = record.setdefault("tasks_done", [])
    formatting = limits.get("format_retries")
    for task in tasks[len(finished):]:
        for_task = [attempt for attempt in record["attempts"] if attempt["task"] == task.id]
        first, started = task_window(record, task.id)
        if started_at is not None:
            started = started_at
        deadline = (started if started is not None else time.time()) + limits["elapsed_seconds"]
        if local:
            deadline = local.begin_task(task)
        maximum = limits["candidate_submissions"]
        while True:
            last = for_task[-1] if for_task else None
            if last is None or last["status"] in ("rejected", "failed"):
                current = [a for a in for_task if a["number"] >= first]
                malformed = sum(map(format_failure, current)) if formatting is not None else 0
                if formatting is not None and malformed > formatting:
                    reason = "Output retry budget exhausted." if truncated(last) else "Formatting retry budget exhausted."
                    journal.block("rejected", reason)
                    return
                remaining = maximum - (len(current) - malformed)
                if remaining <= 0:
                    journal.block(last["status"], "Submission budget exhausted.")
                    return
                if deadline <= time.time():
                    journal.block("trial_timeout", "Time budget expired before generation.")
                    return
                source, digest = current_candidate(record, root)
                check_snapshot(source, digest)
                feedback = last["feedback"] if last else initial_feedback
                if last and formatting is not None:
                    feedback = repair_feedback(for_task, record.get("repair_diagnostics", {}), remaining)
                prompt = prompt_for(task, source, feedback)
                if not local and len(prompt.encode()) > MAX_PROMPT_BYTES:
                    journal.block("input_limit", "Prompt exceeded the local input size limit.")
                    return
                number = len(record["attempts"]) + 1
                if local:
                    last = local.submit(task, number, prompt, source, digest, bool(last))
                    for_task.append(last)
                else:
                    directory = root / f"attempt-{number:02d}"
                    active_worker = worker()
                    available = deadline - time.time()
                    if available <= 0:
                        journal.block("trial_timeout", "Time budget expired before generation.")
                        return
                    options = generation_options(active_worker, record["attempts"], bool(last)) if formatting is not None else {}
                    directory.mkdir(mode=0o700, exist_ok=True)
                    artifact(directory / "prompt.txt", prompt.encode())
                    last = {"number": number, "task": task.id, "status": "reserved", "started_at": time.time(),
                            "source": str(source.relative_to(root)), "source_sha256": digest, "prompt_sha256": sha(prompt.encode()),
                            "prompt_bytes": len(prompt.encode()),
                            **options}
                    record["attempts"].append(last)
                    for_task.append(last)
                    record.update(state="RUNNING", submissions=len(record["attempts"]))
                    journal.save()
                    label = "model call" if formatting is not None else "submission"
                    mode = " · requesting JSON with thinking off" if options.get("direct_json") else ""
                    print(f"Generating {root.name}/{task.id} {label} {len(for_task)}{mode}", flush=True)
                    active_worker.generate(prompt, seed, directory / "reply.json", min(180, available), lease, **options)

            directory = root / f"attempt-{last['number']:02d}"
            if last["status"] == "reserved":
                if local:
                    local.reconcile(last)
                apply_reply(journal, last, directory, root, task.write_paths, allow_create,
                            milestone_mode=formatting is not None)
                if record["state"] == "BLOCKED":
                    return
            if last["status"] == "rejected":
                continue
            if not checks_for(directory / "candidate", last["candidate_sha256"], task.checks, last["checks"], deadline):
                # A round deadline leaves the saved candidate ready for the
                # next case. Do not turn a completed model call into a timeout.
                if record["outcome"] != "check_deadline":
                    last.update(status=record["outcome"], ended_at=time.time())
                    journal.save()
                return
            failures = [item for result in last["checks"].values() for item in result["failures"]]
            if failures:
                last.update(status="failed", ended_at=time.time(), feedback=failures[0])
                journal.save()
                if formatting is not None:
                    name = failures[0]["case"].split(" with args", 1)[0]
                    print(f"{check_score(last)} · First failure at {name}", flush=True)
                    if pattern := failure_pattern(for_task):
                        print(pattern, flush=True)
                continue
            if local:
                record.pop("active_task", None)
            last.update(status="passed", ended_at=time.time())
            finished.append(task.id)
            if len(finished) == len(tasks):
                record.update(state="IN_REVIEW", outcome="checks_passed", ended_at=time.time())
            journal.save()
            if on_verified is not None:
                on_verified(task)
            break


def run_job(root, profile, worker, source=None, condition="guided", seed=None):
    root = safe_run_dir(root, source)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if profile == "vibe":
        manifest, digest = load_manifest(PROJECT / "task.json")
        tasks, verifier = VIBE, VERIFIER
        limits = manifest["limits"]
        target = {**manifest["target"], "manifest_sha256": digest, "source": str(source.resolve())}
    else:
        tasks, verifier = CSV, CSV_VERIFIER
        limits = {"elapsed_seconds": 600, "candidate_submissions": 3, "automatic_frontier_requests": 0}
        target = {"repository": "fresh-csv-project"}
    binding = {"profile": profile, "worker": worker.identity, "condition": condition, "seed": seed, "target": target,
               "verifier_sha256": sha(verifier.read_bytes()), "limits": limits, "python": sys.version,
               "revision": subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(),
               "controller": {path.name: sha(path.read_bytes()) for path in Path(__file__).parent.glob("*.py")},
               "authorization": {"uid": os.getuid(), "trial": str(root), "write_paths": [task.path for task in tasks]},
               "prompt_inputs": {name: sha((PROJECT / name).read_bytes()) for name in ("prompt.md", "guidance.md", "response.md")}}
    with (root / "run.lock").open("a+b") as lease, closing(sqlite3.connect(root / "record.sqlite3")) as database:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Trial is already running.") from exc
        journal = Journal(database, binding)
        record = journal.data
        base = root / "base"
        if "base_sha256" not in record:
            if profile == "vibe":
                export_base(source, base, 30)
            else:
                base.mkdir(exist_ok=True)
                if snapshot(base):
                    raise ValueError("CSV baseline must be empty.")
            record["base_sha256"] = tree_hash(snapshot(base))
            journal.save()
        check_snapshot(base, record["base_sha256"])
        candidate, candidate_sha = current_candidate(record, root)
        check_snapshot(candidate, candidate_sha)
        advance(journal, root, profile, tasks, worker, seed, limits, lease.fileno())
        candidate, candidate_sha = current_candidate(record, root)
        check_snapshot(candidate, candidate_sha)
        if candidate != base:
            artifact(root / "candidate.diff", candidate_diff(base, candidate, [task.path for task in tasks]))
        if "ended_at" not in record:
            record["ended_at"] = time.time()
            journal.save()
        return record
