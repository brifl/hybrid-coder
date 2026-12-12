"""Summarize saved milestone receipts without contacting Git or the worker."""

import os
import re
import shlex

from .controller import artifact
from .live_worker import access_hint, truncated
from .plan_feedback import failure_pattern
from .plan_recovery import retryable
from .progress import budget_summary, blocker_details, case_detail, check_summary, display_state, handoff, short_text


def red(message, stream):
    if stream is not None and stream.isatty() and not os.environ.get("NO_COLOR"):
        return f"\033[1;31m{message}\033[0m"
    return message


def attempt_result(attempt, diagnostic=None):
    checks = attempt.get("checks", {})
    parts = [f"{group} {r['passed']}/{r['ran']}" for group, r in checks.items()]
    if any(r["status"] == "checking" for r in checks.values()):
        parts.append("checks incomplete")
    if truncated(attempt):
        transport = attempt["transport"]
        parts.append("Completion hit the output token limit")
        if (tokens := transport.get("completion_tokens")) is not None:
            parts.append(f"{tokens:,} output tokens")
        if transport.get("empty_content"):
            parts.append("no edit text")
    elif feedback := diagnostic or attempt.get("feedback"):
        if attempt["status"] == "rejected":
            parts.append(f"{feedback['case']} · {short_text(feedback['observed'])}")
        else:
            # Omit case inputs and candidate output from terminal and Markdown.
            detail = feedback["case"].split(" with args", 1)[0]
            expected = re.match(r"exit (-?\d+),", feedback["expected"])
            observed = re.match(r"exit (-?\d+),", feedback["observed"])
            if expected and observed and expected[1] != observed[1]:
                detail += f" expected exit {expected[1]}, got {observed[1]}"
            elif expected and observed:
                detail += " output mismatch"
            kind = case_detail(feedback)["kind"]
            if kind != "exit or output mismatch":
                detail += f" ({kind})"
            parts.append(detail)
    if not parts:
        parts.append(attempt["status"])
    if attempt.get("json_fence"):
        parts.append("JSON fence removed")
    if attempt.get("direct_json"):
        parts.append("requested JSON with thinking off")
    return " · ".join(parts)


def summarize(root, row, *, terminal=None):
    binding = row["binding"]
    branch = binding["branch"].removeprefix("refs/heads/")
    milestone = binding["milestone"]
    done = row.get("tasks_done", [])
    attempts = row["attempts"]
    diagnostics = row.get("repair_diagnostics", {})
    tasks = row.get("tasks") or list(dict.fromkeys([*done, *(a["task"] for a in attempts)]))
    pushes = row.get("publication", {}).get("attempts", 0)
    state = display_state(row)
    command = f"hybrid-coder implement --branch {shlex.quote(branch)} --milestone {shlex.quote(milestone)}"
    resume = command + (" --push" if row.get("push_requested") else "")
    owner, action = handoff(row)
    lines = [f"{state} · {milestone} · {branch}", f"Next up · {owner} · {action}"]
    if binding.get("mode") == "brief":
        lines.append(budget_summary(row))
        lines.append(f"Review policy {row.get('review_policy', 'pending')}")
        origins = list(row.get("check_origins", {}).values())
        if origins:
            lines.append("Check groups by origin - " + ", ".join(
                f"{origin} {origins.count(origin)}" for origin in sorted(set(origins))))
        lines.append("Independent gaps " + (", ".join(row.get("gaps", [])) or "none"))
        calls = list(row.get("calls", {}).values())
        for stage in dict.fromkeys(c["stage"] for c in calls):
            group = [c for c in calls if c["stage"] == stage]
            def total(key):
                return sum(c[key] for c in group) if all(key in c for c in group) else "unknown"
            lines.append(f"- {stage} - {len(group)} calls, {total('prompt_tokens')} input, "
                         f"{total('completion_tokens')} output, {sum(c.get('seconds',0) for c in group):.1f}s")
        lines.append(f"Active {row.get('active_seconds',0):.1f}s - verifier {row.get('verifier_seconds',0):.1f}s")
        if "plan.json" in row.get("pins", {}):
            lines.append(f"Plan and coverage by check origin - {root / 'plan.json'}")
        if digest := row.get("pins", {}).get("worker-tests.json"):
            lines.append(f"Frozen worker tests - {root / 'worker-tests.json'} - SHA256 {digest}")
        if row.get("review_hold"):
            lines.append(row["review_hold"])
    retrying = retryable(row)
    reason = row.get("reason") or {
        "REMOTE_MOVED": "The remote branch changed. Publication stopped to preserve the candidate.",
        "PUSH_BLOCKED": "Git did not confirm publication of the verified commit.",
    }.get(state)
    if reason:
        task = tasks[len(done)] if len(done) < len(tasks) else None
        entries = [a for a in attempts if a["task"] == task] if retrying else []
        if retrying:
            if row.get("outcome") in ("failed", "rejected") and entries:
                reason = f"{task} · {attempt_result(entries[-1])} · {reason}"
            else:
                reason = f"{task or 'Final checks'} · {reason}"
        lines.append(red(f"ERROR: {short_text(reason)}", terminal))
        for label, value in blocker_details(row):
            lines.append(f"{label} · {value}")
        if pattern := failure_pattern(entries):
            lines.append(pattern)
        if entries and (entries[-1]["status"] == "rejected" or row.get("outcome") == "trial_timeout"):
            checked = next((a for a in reversed(entries) if a["status"] == "failed"), None)
            if checked:
                result = attempt_result(checked, diagnostics.get(str(checked["number"])))
                lines.append(f"Last checked candidate · {result}")
        if hint := access_hint(reason):
            lines.append(hint)
    if state == "ENVIRONMENT_BLOCKED" and not row["submissions"]:
        lines.append("Stopped before the first task. No project source was sent to the model.")
    lines.extend(("", f"Pinned base: `{binding['base']}`"))
    if remote := row.get("remote_head"):
        lines.append(f"Last observed remote head: `{remote}`")
    if commit := row.get("commit"):
        lines.append(f"Candidate commit: `{commit}`")
    if row.get("commit") and (quality := row.get("quality")):
        lines.append(f"Ruff {quality['ruff']} · changed files formatted: {len(quality['formatted'])}")
        lines.append(f"Implementation notes: `{row['notes']}`")
    lines.extend(("", f"Verified tasks: {len(done)}/{len(tasks)} · Model calls: {row['submissions']} · Push attempts: {pushes}"))
    for task in tasks:
        entries = [attempt for attempt in attempts if attempt["task"] == task]
        result = "verified" if task in done else entries[-1]["status"] if entries else "pending"
        lines.append(f"- `{task}` — {result}, {len(entries)} model call{'s' if len(entries) != 1 else ''}")
        for index, entry in enumerate(entries, 1):
            result = attempt_result(entry, diagnostics.get(str(entry["number"])))
            lines.append(f"  - Attempt {index} · {result}")
    for entry in row.get("recoveries", []):
        detail = f"Reused saved reply {entry['reused_reply']}." if "reused_reply" in entry else "New repair round."
        if entry.get("clock_only"):
            detail = "Renewed the deadline and kept completed work."
        elif entry.get("outcome") == "trial_timeout":
            detail = "New repair round after the previous deadline expired."
        if entry.get("diagnostic_checks"):
            detail += " Rechecked the failed case for a clearer diagnostic."
        lines.append(f"Recovery for `{entry['task'] or 'final checks'}` · {detail}")
    if check := row.get("current_check"):
        if state in ("CHECKING", "INTERRUPTED"):
            lines.append(f"Last started check: `{check}`")
    if final := row.get("final_checks"):
        lines.extend(("", "Final check receipts · " + check_summary(final, row.get("final_count"))))
        for group, result in final.items():
            suffix = " so far, group incomplete" if result["status"] == "checking" else ""
            lines.append(f"- `{group}` — {result['passed']}/{result['ran']} passed{suffix}")
    if final_failure := row.get("first_final_failure"):
        lines.extend(("", f"Final failure: {final_failure['case'].split(' with args', 1)[0]}."))
    retry = (f"Repeat your original start script command to reuse `.env`. "
             f"For a direct CLI run, repeat `{resume}`." if row.get("push_requested") else f"Repeat `{resume}`.")
    recovery = {
        "VERIFIED": f"Authorize publication with `{command} --push`.",
        "IN_REVIEW": "Inspect the candidate diff and final receipts for independent review.",
        "REMOTE_MOVED": ("Review the preserved candidate. Commit an updated plan with a new milestone ID on the current "
                         "remote branch, then launch that ID to verify against the new base."),
        "PUSH_BLOCKED": f"Check Git access. {retry}",
        "ENVIRONMENT_BLOCKED": ("Check setup from the Hybrid Coder directory with "
                                f"`./hybrid-coder-start.sh --check`. {retry}"),
        "BLOCKED": "The saved candidate and check receipts are available for review.",
        "INTERRUPTED": f"{retry} Completed task receipts will be reused.",
        "PUBLISHED": "The remote confirmed the verified commit.",
    }
    if retrying and row["outcome"] in ("trial_timeout", "check_timeout", "check_deadline"):
        recovery["BLOCKED"] = ("Repeat the original launch without extra flags for a fresh time budget. "
                               "Completed calls and checks will be reused.")
    elif retrying:
        recovery["BLOCKED"] = ("Repeat the original launch without extra flags to retry this task. "
                               "Verified tasks will be reused.")
    lines.extend(("", recovery.get(state, f"Resume with `{resume}` if the launch has stopped."), "", f"Run records: {root}"))
    if (root / "candidate.diff").exists():
        lines.append("Candidate diff: `candidate.diff`")
    lines.append("Durable receipts: `record.sqlite3`")
    return "\n".join(lines) + "\n"


def save_report(root, row):
    artifact(root / "report.md", summarize(root, row).encode())
    return root, row

def manual_effort(path):
    """Display operator-reported measurements separately from model receipts."""
    from .plan import fields, parse_json

    values = parse_json(path.read_bytes(), "effort")
    fields(values, "preparation review corrections abandoned")
    columns = ("operator_seconds", "frontier_output_tokens")
    for group in values.values():
        fields(group, " ".join(columns))
        if any(v is not None and (type(v) is not int or v < 0) for v in group.values()):
            raise ValueError("Use nonnegative integer measurements or null for unknown.")
    lines = ["Manual measurements"]
    for key in columns:
        counts = [group[key] for group in values.values()]
        total = "unknown" if None in counts else sum(counts)
        lines.append(f"{key} {total}")
    return "\n".join(lines)
