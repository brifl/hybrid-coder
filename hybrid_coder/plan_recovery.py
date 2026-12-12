"""Reopen an exhausted plan task without replaying completed model calls."""

from dataclasses import replace
import json
import time

from .controller import Journal
from .live_worker import completion
from .m2 import check_snapshot, task_window
from .plan import run_checks, validate_receipt
from .project001 import sha
from .workspace import unwrap_json


# Only migrate known controllers with the same pinned inputs. a3f2cb5
# charged every reply against the three-edit budget. fc3a00b already
# understood fences and used the current repair limits.
LEGACY_CONTROLLER = "355820fe7d6c03192c101512b1464535b213a62895d22d5cf9c36116c3f19752"
OPT_IN_CONTROLLER = "293a1ecd728982dcf4fde8f9a3cac6c769f5a7b08135019ae7f3e04350dbf140"
AUTO_RETRY_CONTROLLER = "b532510bf7c1a6c6b3a2271afba6c2aa6b3766b876374ee5c3d8cd265fb69b32"
DIRECT_JSON_CONTROLLER = "d92433da153674e13aa00404f6800c92e08611db9dd3f5c0aa1c1cc1c9f1876b"
INTERFACE_CONTROLLER = "3613bc7afaf5d84b936aacba5c607d3479c4736ce4752887bbe528c13ef2ecdc"
DEADLINE_CONTROLLER = "a47accb0a9f4362d35b2efa8c90a6696323dea181570ff53e9461bfd56fe1204"
HANDOFF_CONTROLLER = "5f6095d78b021d4638b0097ff3a0fd821c5a326e3b51e0429d4235f8bd185a46"
RELEASE_CONTROLLER = "4d8de3b3378ee6c6c615ece0745fd3a11934f23274e2617d9a1fda38ce4777e7"
PRE_NOTES_GUIDE = "cf7d799a61f9d8d685c7b6e86c7a5af4186cf154834c9940080195ade3625f0d"
LEGACY_LIMITS = {"candidate_submissions": 3, "elapsed_seconds": 600, "automatic_frontier_requests": 0}


ANCHOR_CONTROLLER = "7aaf76df569099626e8f03a745e3ed8b4a64d2371bf78cd2fb2408fae1daadca"
PR1_GUIDE = "7f9bf6a4f928d7513cbf10e866998d01b9fa9d7cf9498eb5d1ebac053081228b"


def retryable(row):
    if row.get("binding", {}).get("mode") == "brief":
        return False
    if row["state"] != "BLOCKED" or row.get("verified") or row.get("publication"):
        return False
    outcome = row.get("outcome")
    # Older controllers used check_timeout for both the task deadline and
    # an individual case hitting its wall limit. Never retry the latter.
    if outcome == "check_deadline" or (outcome == "check_timeout"
            and row.get("reason", "").startswith("Time budget expired at ")):
        return bool(row.get("current_check"))
    if row.get("commit"):
        return False
    if outcome == "trial_timeout":
        return not row["attempts"] or row["attempts"][-1]["status"] in ("passed", "failed", "rejected")
    return outcome in ("failed", "rejected") and bool(row["attempts"])


def expired_on_resume(row):
    """Recognize a clock that already expired between launches, once under the lock."""
    if (row["state"] not in ("RUNNING", "CHECKING", "ENVIRONMENT_BLOCKED", "IN_REVIEW")
            or row.get("verified") or row.get("publication")):
        return False
    index = len(row.get("tasks_done", []))
    tasks = row.get("tasks", [])
    if index < len(tasks):
        _, started = task_window(row, tasks[index])
    else:
        started = row.get("final_started_at")
    return started is not None and started + row["binding"]["limits"]["elapsed_seconds"] <= time.time()


def validate_history(row, plan, root, *, resuming, previous_handoff=False):
    source, digest = root / "base", row["base_sha256"]
    check_snapshot(source, digest)
    done = []
    raw = None
    for number, attempt in enumerate(row["attempts"], 1):
        directory = root / f"attempt-{number:02d}"
        if (len(done) >= len(plan.tasks) or attempt["number"] != number
                or attempt["task"] != plan.tasks[len(done)].id
                or attempt["source"] != str(source.relative_to(root)) or attempt["source_sha256"] != digest):
            raise ValueError("Saved attempt does not match the pinned task or candidate.")
        pending = resuming and number == len(row["attempts"])
        status = attempt["status"]
        if pending and status == "reserved":
            # apply_reply reconciles a durable reply or blocks an uncertain
            # request. Neither case authorizes another call here.
            if "candidate_sha256" in attempt:
                raise ValueError("Unexpected candidate on a reserved call.")
            continue
        raw = (directory / "reply.json").read_bytes()
        if sha(raw) != attempt["reply_sha256"]:
            raise ValueError("Saved worker reply changed.")
        if status == "rejected" and "candidate_sha256" not in attempt:
            continue
        partial = pending and status in ("checking", "check_timeout")
        if status not in ("passed", "failed") and not partial:
            raise ValueError("Inconsistent saved task result.")
        source, digest = directory / "candidate", attempt["candidate_sha256"]
        check_snapshot(source, digest)
        checks = attempt["checks"]
        groups = plan.tasks[len(done)].checks
        if tuple(checks) != (groups[:len(checks)] if partial else groups):
            raise ValueError("Saved check receipts do not match the task and candidate.")
        for group, receipt in checks.items():
            validate_receipt(group, plan.checks[group], digest, receipt, partial=partial)
        if partial:
            continue
        passed = all(r["status"] == "passed" for r in checks.values())
        if passed != (status == "passed"):
            raise ValueError("Inconsistent saved task result.")
        if passed:
            done.append(attempt["task"])
    final = bool(row.get("commit"))
    if final and previous_handoff and "release_source_sha256" not in row:
        # f33c5d1 recorded both snapshots but did not name their relationship.
        # Only that controller can supply a legacy, documented release.
        if row.get("notes") != plan.notes_path or not (root / "release" / plan.notes_path).is_file():
            raise ValueError("Missing implementation notes in the saved release.")
        row["release_source_sha256"] = digest
    edits = row["submissions"]
    if row["binding"].get("mode") == "brief":
        edits = sum(c["folder"].startswith("attempt-") for c in row["calls"].values())
    if (done != row.get("tasks_done", []) or (final and len(done) != len(plan.tasks))
            or len(row["attempts"]) != edits
            or (final and (not resuming or row.get("release_source_sha256") != digest))
            or (not resuming and row["outcome"] in ("failed", "rejected")
                and row["attempts"][-1]["status"] != row["outcome"])):
        raise ValueError("Inconsistent saved milestone progress.")
    if final:
        # The release includes controller formatting and notes. Its checks
        # belong to the committed export, never the raw worker snapshot.
        check_snapshot(root / "release", row["final_sha256"])
        check_snapshot(root / "verified", row["final_sha256"])
    return raw


def recover(database, binding, previous, root, plan, *, upgrade_only=False):
    old = previous["binding"]
    upgraded = old != binding
    digest = sha(json.dumps(old["controller"], sort_keys=True).encode())
    if upgraded:
        allowed = {LEGACY_CONTROLLER: LEGACY_LIMITS, OPT_IN_CONTROLLER: binding["limits"],
                   AUTO_RETRY_CONTROLLER: binding["limits"], DIRECT_JSON_CONTROLLER: binding["limits"],
                   INTERFACE_CONTROLLER: binding["limits"], DEADLINE_CONTROLLER: binding["limits"],
                   HANDOFF_CONTROLLER: binding["limits"], RELEASE_CONTROLLER: binding["limits"],
                   ANCHOR_CONTROLLER: binding["limits"]}
        expected = {**binding, "controller": old["controller"], "limits": allowed.get(digest)}
        if digest not in (HANDOFF_CONTROLLER, RELEASE_CONTROLLER, ANCHOR_CONTROLLER) and old["response_sha256"] == PRE_NOTES_GUIDE:
            expected["response_sha256"] = PRE_NOTES_GUIDE
        if old["response_sha256"] == PR1_GUIDE:
            expected["response_sha256"] = PR1_GUIDE
        if digest not in allowed or old != expected:
            raise ValueError("Pinned inputs or controller changed. Cannot retry this saved task.")

    journal = Journal(database, old)
    row = journal.data
    resuming = row["state"] != "BLOCKED" or row["outcome"] in ("check_deadline", "check_timeout")
    if upgraded and row.get("commit") and digest not in (HANDOFF_CONTROLLER, RELEASE_CONTROLLER, ANCHOR_CONTROLLER):
        raise ValueError("This saved commit predates release checks. Review it with the original controller.")
    raw = validate_history(row, plan, root, resuming=resuming, previous_handoff=digest == HANDOFF_CONTROLLER)
    last = row["attempts"][-1] if row["attempts"] else None
    entry = {"started_at": time.time(), "reason": row.get("reason", "Expired between launches."),
             "outcome": row.get("outcome", "expired_resume"), "clock_only": resuming}
    if upgraded:
        entry.update(previous_binding=old, previous_worker=row.get("worker"))
        if last and last["status"] == "reserved" and old["response_sha256"] == PRE_NOTES_GUIDE:
            last["pre_notes_reply"] = True
        row["binding"] = binding
        if row.get("worker", {}).get("max_tokens") == 8192:
            row["worker"] = {**row["worker"], "max_tokens": binding["limits"]["max_tokens"]}
        if upgrade_only:
            # An update during an active round does not buy another call or
            # restart its clock. Keep the existing receipts and task window.
            row.setdefault("upgrades", []).append(old)
            print("Resuming with the updated controller. Keeping the current budget.", flush=True)
            return journal

    if row.get("commit"):
        entry.update(task=None, previous_start=row["final_started_at"])
        row["final_started_at"] = entry["started_at"]
        print("Renewing the final check deadline. Keeping the candidate commit.", flush=True)
    else:
        task = plan.tasks[len(row["tasks_done"])].id
        first, _ = task_window(row, task)
        entry.update(task=task, first_attempt=first if resuming else len(row["attempts"]) + 1)
        if resuming:
            print(f"Renewing the deadline for {task}. Keeping completed calls and checks.", flush=True)
            if last and last["status"] == "check_timeout":
                entry.update(previous_end=last.pop("ended_at", None))
                last["status"] = "checking"
        else:
            print(f"Retrying {task} with a fresh repair budget.", flush=True)

    # Only the old parser rejected an otherwise usable fenced answer. Use
    # the original receipt, including its hash, via the normal validation path.
    if (old["limits"] == LEGACY_LIMITS and last and last["status"] == "rejected"
            and last["feedback"]["case"] == "invalid edit response"):
        _, proposal = completion(json.loads(raw))
        if proposal and unwrap_json(proposal) != proposal:
            entry.update(first_attempt=last["number"], reused_reply=last["number"],
                         previous_feedback=last.pop("feedback"), previous_end=last.pop("ended_at"))
            last["status"] = "reserved"
            print(f"Rechecking saved reply {last['number']} without a new model call.", flush=True)
    row.setdefault("recoveries", []).append(entry)
    row["state"] = "RUNNING"
    row.pop("reason", None)
    row.pop("outcome", None)
    return journal


def refresh_diagnostic(journal, plan, candidate, digest):
    """Recover a missing assertion from an older, clipped failure receipt once."""
    row = journal.data
    if not row.get("recoveries") or len(row["tasks_done"]) >= len(plan.tasks):
        return
    recovery = row["recoveries"][-1]
    task = plan.tasks[len(row["tasks_done"])]
    if recovery["task"] != task.id or "previous_binding" not in recovery:
        return
    failed = next((a for a in reversed(row["attempts"]) if a.get("candidate_sha256") == digest
                   and a["task"] == task.id and a["status"] == "failed"), None)
    if not failed or str(failed["number"]) in row.get("repair_diagnostics", {}):
        return
    feedback = failed["feedback"]
    if len(feedback["observed"].partition(", stderr tail ")[2]) < 400:
        return

    # Select only a trusted case from the pinned task. This receipt can guide
    # a repair but cannot count toward acceptance or overwrite earlier checks.
    name = feedback["case"].split(" with args", 1)[0]
    group, _, case_id = name.partition("/")
    if group not in task.checks:
        raise ValueError("Saved failure does not belong to the current task.")
    profile = plan.checks[group]
    case = next((item for item in profile["cases"] if item["id"] == case_id), None)
    if case is None:
        raise ValueError("Saved failure is absent from the pinned check.")
    single = replace(plan, checks={group: {**profile, "cases": (case,)}})
    results = recovery.setdefault("diagnostic_checks", {})
    deadline = recovery["started_at"] + row["binding"]["limits"]["elapsed_seconds"]
    print(f"Refreshing the clipped diagnostic for {name}.", flush=True)
    if not run_checks(journal, single, candidate, digest, [group], results, deadline):
        return
    failures = results[group]["failures"]
    if not failures:
        journal.block("inconsistent_check", f"{name} passed on an unchanged failing candidate. Review the check.")
        return
    row.setdefault("repair_diagnostics", {})[str(failed["number"])] = failures[0]
    journal.save()
