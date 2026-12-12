"""Reopen an exhausted plan task without replaying completed model calls."""

from dataclasses import replace
import json
import time

from .controller import Journal
from .live_worker import completion
from .m2 import check_snapshot
from .plan import run_checks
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
PRE_NOTES_GUIDE = "cf7d799a61f9d8d685c7b6e86c7a5af4186cf154834c9940080195ade3625f0d"
LEGACY_LIMITS = {"candidate_submissions": 3, "elapsed_seconds": 600, "automatic_frontier_requests": 0}


def retryable(row):
    return (row["state"] == "BLOCKED" and row.get("outcome") in ("failed", "rejected")
            and not row.get("commit") and not row.get("verified") and bool(row["attempts"]))


def validate_history(row, plan, root):
    source, digest = root / "base", row["base_sha256"]
    check_snapshot(source, digest)
    done = []
    for number, attempt in enumerate(row["attempts"], 1):
        directory = root / f"attempt-{number:02d}"
        if (len(done) >= len(plan.tasks) or attempt["number"] != number
                or attempt["task"] != plan.tasks[len(done)].id
                or attempt["source"] != str(source.relative_to(root)) or attempt["source_sha256"] != digest):
            raise ValueError("Saved attempt does not match the pinned task or candidate.")
        raw = (directory / "reply.json").read_bytes()
        if sha(raw) != attempt["reply_sha256"]:
            raise ValueError("Saved worker reply changed.")
        if attempt["status"] == "rejected":
            continue
        source, digest = directory / "candidate", attempt["candidate_sha256"]
        check_snapshot(source, digest)
        checks = attempt["checks"]
        if (set(checks) != set(plan.tasks[len(done)].checks)
                or any(result["candidate_sha256"] != digest for result in checks.values())):
            raise ValueError("Saved check receipts do not match the task and candidate.")
        if attempt["status"] == "passed" and all(r["status"] == "passed" for r in checks.values()):
            done.append(attempt["task"])
        elif attempt["status"] != "failed":
            raise ValueError("Inconsistent saved task result.")
    if (done != row["tasks_done"] or len(done) >= len(plan.tasks) or len(row["attempts"]) != row["submissions"]
            or row["attempts"][-1]["status"] != row["outcome"]):
        raise ValueError("Inconsistent saved milestone progress.")
    return raw


def recover(database, binding, previous, root, plan):
    old = previous["binding"]
    upgraded = old != binding
    if upgraded:
        digest = sha(json.dumps(old["controller"], sort_keys=True).encode())
        allowed = {LEGACY_CONTROLLER: LEGACY_LIMITS, OPT_IN_CONTROLLER: binding["limits"],
                   AUTO_RETRY_CONTROLLER: binding["limits"], DIRECT_JSON_CONTROLLER: binding["limits"],
                   INTERFACE_CONTROLLER: binding["limits"]}
        expected = {**binding, "controller": old["controller"], "limits": allowed.get(digest)}
        if old["response_sha256"] == PRE_NOTES_GUIDE:
            expected["response_sha256"] = PRE_NOTES_GUIDE
        if digest not in allowed or old != expected:
            raise ValueError("Pinned inputs or controller changed. Cannot retry this saved task.")

    journal = Journal(database, old)
    row = journal.data
    raw = validate_history(row, plan, root)
    last = row["attempts"][-1]
    entry = {"task": last["task"], "started_at": time.time(), "first_attempt": last["number"] + 1,
             "reason": row["reason"], "outcome": row["outcome"]}
    if upgraded:
        entry.update(previous_binding=old, previous_worker=row["worker"])
        row["binding"] = binding
        if row["worker"].get("max_tokens") == 8192:
            row["worker"] = {**row["worker"], "max_tokens": binding["limits"]["max_tokens"]}

    # Only the old parser rejected an otherwise usable fenced answer. Use
    # the original receipt, including its hash, via the normal validation path.
    if old["limits"] == LEGACY_LIMITS and last["status"] == "rejected" and last["feedback"]["case"] == "invalid edit response":
        _, proposal = completion(json.loads(raw))
        if proposal and unwrap_json(proposal) != proposal:
            entry.update(first_attempt=last["number"], reused_reply=last["number"],
                         previous_feedback=last.pop("feedback"), previous_end=last.pop("ended_at"))
            last["status"] = "reserved"
            print(f"Rechecking saved reply {last['number']} without a new model call.", flush=True)
    row.setdefault("recoveries", []).append(entry)
    row["state"] = "RUNNING"
    row.pop("reason")
    row.pop("outcome")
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
