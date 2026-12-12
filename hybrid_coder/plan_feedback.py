"""Derive plan repair hints from completed task checks, never model claims."""

import re


def check_score(attempt):
    results = attempt["checks"].values()
    return f"{sum(r['passed'] for r in results)}/{sum(r['ran'] for r in results)} cases passed"


def failure_pattern(attempts):
    """Summarize the latest checked candidate, skipping unapplied proposals."""
    checked = (a for a in reversed(attempts) if a["status"] == "failed")
    latest = next(checked, None)
    if not latest:
        return ""
    first = latest["feedback"]
    keys = ("case", "expected", "observed")
    streak = 1
    for previous in checked:
        if any(previous["feedback"][key] != first[key] for key in keys):
            break
        streak += 1
    shared = sum(f["observed"] == first["observed"] and f["expected"] == first["expected"]
                 for receipt in latest["checks"].values() for f in receipt["failures"])
    parts = []
    if shared > 1:
        parts.append(f"{shared} cases share the first failure")
    if streak > 1:
        parts.append(f"Same first failure on {streak} consecutive checked candidates")
    return " · ".join(parts)


def source_location(stderr, allowed):
    # A traceback can include the private harness or even forged paths.
    # Never read a path or reproduce a line of code supplied by stderr.
    location = None
    for path, line in re.findall(r'^  File "/target/([^"\n]+)", line ([1-9][0-9]{0,6})\b', stderr, re.M):
        if path in allowed:
            location = [path, int(line)]
    return location


def repair_notes(feedback, sources):
    if issue := feedback.get("rejection"):
        yield "The last proposal was not applied. Use the source shown here for every edit."
        if issue == "quality":
            yield ("Correct the reported Python issue in your proposed code. Resend the complete change "
                   "including documentation. The controller handles formatting and line endings.")
        if issue == "edit application":
            yield "Copy a unique before string verbatim from the supplied file, including indentation."
        if issue == "invalid edit response":
            yield "Use one JSON object. For edits include kind, documentation and edits at the top level."
    if progress := feedback.get("progress"):
        yield progress
    if "expected a bytes-like object, int found" in feedback["observed"]:
        yield ("Iterating a single bytes object yields integers. Check whether a caller expecting chunks "
               "received raw bytes instead. Compare success and error paths, including shared helpers.")
    if location := feedback.get("location"):
        path, line = location
        lines = sources.get(path, "").splitlines()
        if 0 < line <= len(lines):
            yield f"Relevant task frame at {path}:{line}  {lines[line - 1].strip()[:200]}"
    if pattern := feedback.get("pattern"):
        yield (f"{pattern}. Reconsider the common cause. Trace the public entry point through its helpers "
               "and back to the caller. Check callback use, return shape and types on every path. "
               "Avoid repeating a change that left the failure unchanged.")
