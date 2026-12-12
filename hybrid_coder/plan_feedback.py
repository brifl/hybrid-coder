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


def trigger_notes(sources, design):
    """Compare simple trigger predicates with values listed in the supplied design."""
    comparisons = re.compile(r"\b(?:NEW|OLD)\.(\w{1,64})\s*(?:==?|!=|<>|IS(?:\s+NOT)?)\s*'(\w{1,64})'", re.I)
    found = False
    for path, source in sources.items():
        if not re.search(r"\bCREATE\s+(?:TEMP(?:ORARY)?\s+)?TRIGGER\b", source, re.I):
            continue
        if not found:
            found = True
            yield ("For a SQLite trigger, trace each required transition separately. UPDATE OF fires only when "
                   "the statement assigns a watched column. Check the column list, WHEN and the inner WHERE "
                   "together. Compare OLD and NEW with NULL-safe tests. Preserve unrelated edits.")
        for match in comparisons.finditer(source):
            field, value = match.groups()
            domain = re.search(rf"\b{re.escape(field)}\s*\(([\w-]+(?:,\s*[\w-]+)+)\)", design, re.I)
            if not domain or value.casefold() in {v.strip().casefold() for v in domain[1].split(",")}:
                continue
            yield (f"{path} tests {match[0]}, but the design lists {field} ({domain[1]}). "
                   "Check whether this event changes a different column while that field stays unchanged.")
            marker = re.search(rf"\b{re.escape(value)}_\w{{1,64}}\b", design, re.I)
            if marker and re.search(rf"\b{re.escape(marker[0])}\b", source, re.I):
                yield (f"Check {marker[0]} in the supplied schema. If it records that event, an update "
                       f"of {marker[0]} alone must both fire the trigger and satisfy its predicates. "
                       f"Trace NULL to non-NULL while {field} stays unchanged. Check the reverse separately.")
            return


def repair_notes(feedback, sources, write_paths, design):
    if issue := feedback.get("rejection"):
        yield "The last proposal was not applied. Use the source shown here for every edit."
        if issue == "quality":
            yield ("Correct the reported Python issue in your proposed code. Resend the complete change "
                   "including documentation. The controller handles formatting and line endings.")
        if issue in ("edit application", "invalid edit anchor"):
            yield ("Resend the complete change. Copy a short unique before string verbatim from the "
                   "current file, including indentation. For multiple matches add adjacent context.")
        if issue == "invalid edit response":
            yield "Use one JSON object. For edits include kind, documentation and edits at the top level."
    if progress := feedback.get("progress"):
        yield progress
    triggers = []
    if "AssertionError" in feedback["observed"] or feedback.get("pattern"):
        triggers = list(trigger_notes({path: sources[path] for path in write_paths}, design))
        yield from triggers
    if "expected a bytes-like object, int found" in feedback["observed"]:
        yield ("Iterating a single bytes object yields integers. Check whether a caller expecting chunks "
               "received raw bytes instead. Compare success and error paths, including shared helpers.")
    if location := feedback.get("location"):
        path, line = location
        lines = sources.get(path, "").splitlines()
        if 0 < line <= len(lines):
            yield f"Relevant task frame at {path}:{line}  {lines[line - 1].strip()[:200]}"
    if pattern := feedback.get("pattern"):
        if triggers:
            yield f"{pattern}. Check which updates can actually fire the trigger before changing its body again."
            return
        yield (f"{pattern}. Reconsider the common cause. Trace the public entry point through its helpers "
               "and back to the caller. Check callback use, return shape and types on every path. "
               "Avoid repeating a change that left the failure unchanged.")
