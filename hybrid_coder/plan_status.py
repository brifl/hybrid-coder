"""Summarize saved milestone receipts without contacting Git or the worker."""

import os
import shlex

from .controller import artifact
from .live_worker import access_hint


def red(message, stream):
    if stream is not None and stream.isatty() and not os.environ.get("NO_COLOR"):
        return f"\033[1;31m{message}\033[0m"
    return message


def summarize(root, row, *, terminal=None):
    binding = row["binding"]
    branch = binding["branch"].removeprefix("refs/heads/")
    milestone = binding["milestone"]
    done = row.get("tasks_done", [])
    attempts = row["attempts"]
    tasks = row.get("tasks") or list(dict.fromkeys([*done, *(a["task"] for a in attempts)]))
    pushes = row.get("publication", {}).get("attempts", 0)
    state = row["state"]
    if row.get("interrupted"):
        state = "INTERRUPTED"
    elif state == "IN_REVIEW" and not row.get("verified"):
        state = "FINAL_CHECKS_PENDING"
    command = f"hybrid-coder implement --branch {shlex.quote(branch)} --milestone {shlex.quote(milestone)}"
    resume = command + (" --push" if row.get("push_requested") else "")
    lines = [f"{state} · {milestone} · {branch}"]
    reason = row.get("reason") or {
        "REMOTE_MOVED": "The remote branch changed. Publication stopped to preserve the candidate.",
        "PUSH_BLOCKED": "Git did not confirm publication of the verified commit.",
    }.get(state)
    if reason:
        lines.append(red(f"ERROR: {reason}", terminal))
        if hint := access_hint(reason):
            lines.append(hint)
    if state == "ENVIRONMENT_BLOCKED" and not row["submissions"]:
        lines.append("Stopped before the first task. No project source was sent to the model.")
    lines.extend(("", f"Pinned base: `{binding['base']}`"))
    if remote := row.get("remote_head"):
        lines.append(f"Last observed remote head: `{remote}`")
    if commit := row.get("commit"):
        lines.append(f"Candidate commit: `{commit}`")
    lines.extend(("", f"Verified tasks: {len(done)}/{len(tasks)} · Model submissions: {row['submissions']} · Push attempts: {pushes}"))
    for task in tasks:
        entries = [attempt for attempt in attempts if attempt["task"] == task]
        result = "verified" if task in done else entries[-1]["status"] if entries else "pending"
        lines.append(f"- `{task}` — {result}, {len(entries)} submission(s)")
    if check := row.get("current_check"):
        if state in ("CHECKING", "INTERRUPTED"):
            lines.append(f"Last started check: `{check}`")
    if row.get("final_checks"):
        lines.extend(("", "Final check receipts"))
        for group, result in row["final_checks"].items():
            lines.append(f"- `{group}` — {result['passed']}/{result['ran']} passed")
    first_failure = next((attempt["feedback"] for attempt in attempts if "feedback" in attempt), None)
    if first_failure:
        case = first_failure["case"].split(" with args", 1)[0]
        lines.extend(("", f"First task failure: {case}."))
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
        "BLOCKED": "Inspect the saved attempt and check receipts before preparing a new milestone.",
        "INTERRUPTED": f"{retry} Completed task receipts will be reused.",
        "PUBLISHED": "The remote confirmed the verified commit.",
    }
    lines.extend(("", recovery.get(state, f"Resume with `{resume}` if the launch has stopped."), "", f"Run records: {root}"))
    if (root / "candidate.diff").exists():
        lines.append("Candidate diff: `candidate.diff`")
    lines.append("Durable receipts: `record.sqlite3`")
    return "\n".join(lines) + "\n"


def save_report(root, row):
    artifact(root / "report.md", summarize(root, row).encode())
    return root, row
