"""Frozen task and check profiles for the two M2 runs."""

from dataclasses import dataclass
import json

from .checks import check_counts
from .project001 import CHECKS, PROJECT, ROOT, RUNNER, VERIFIER, prompt_input, unique_keys
from .sandbox import run_isolated


@dataclass(frozen=True)
class Task:
    id: str
    path: str
    checks: tuple[tuple[str, int], ...]
    instruction: str = ""

    @property
    def write_paths(self):
        return (self.path,)


VIBE = (Task("vibe-executor-report", RUNNER, tuple((check, count) for check, (count, _) in CHECKS.items())),)
CSV_VERIFIER = ROOT / "projects/002-task-csv/verify.py"
CSV_CONTRACT = """Build a task-list CSV exporter with only Python 3.11+ standard-library dependencies.
Input is a JSON array of objects with exactly two fields, a nonempty string title and a boolean completed.
Preserve input row order. Output UTF-8 CSV with the header title,completed, LF line endings, true/false boolean
values, and standard CSV escaping for commas, quotes and line breaks. An empty list produces the header and LF.
Reject invalid input, including non-arrays, wrong keys, empty titles and non-boolean completed values.
"""
CSV = (
    Task("exporter", "exporter.py", (("exporter", 4),),
         "Implement export_tasks(tasks) returning CSV text. Raise ValueError for invalid input. Use csv.writer."),
    Task("cli", "export_tasks.py", (("cli", 4),),
         "Implement python3 export_tasks.py TASKS.json. Read UTF-8 JSON and call export_tasks from exporter.py. "
         "On success write only CSV to stdout and exit 0. On errors write a diagnostic to stderr, leave stdout empty and exit 2."),
    Task("tests", "test_exporter.py", (("tests", 5),),
         "Write at least three unittest cases exercising the public exporter or CLI. Cover empty, escaped and invalid "
         "input. Make tests discoverable using python3 -m unittest discover. Keep implementation files unchanged."),
)

VIBE_EXPECTED = {
    "test_different_stdout_reports_are_ambiguous": "distinct prefixed stdout reports cause controlled exit 2",
    "test_identical_stdout_reports_are_ambiguous": "duplicate stdout reports cause controlled exit 2",
    "test_invalid_prefix_line_also_counts": "multiple prefixed lines cause controlled exit 2 even if one is malformed",
    "test_stderr_alone_cannot_supply_a_result": "a report on stderr alone causes controlled exit 2",
    "test_stderr_cannot_replace_stdout": "the receipt records stdout report A and keeps stderr diagnostic",
    "test_stdout_with_whitespace_and_logs": "stdout report A is recorded despite surrounding whitespace and logs",
    "test_embedded_marker_in_a_log_is_ordinary_text": "the receipt records A and ignores the embedded marker",
    "test_missing_result_is_an_error": "controlled exit 2 with the existing missing-result diagnostic",
    "test_malformed_single_report_does_not_replace_receipt": "controlled exit 2 with the existing invalid-payload diagnostic",
    "test_nonzero_exit_overrides_well_formed_output": "controlled exit 2 with the executor exit status diagnostic",
}
BASELINE_CASES = {
    "test_different_stdout_reports_are_ambiguous", "test_identical_stdout_reports_are_ambiguous",
    "test_invalid_prefix_line_also_counts", "test_stderr_alone_cannot_supply_a_result", "test_stderr_cannot_replace_stdout",
}


def worker_prompt(profile, task, source, condition, feedback):
    if profile == "vibe":
        prompt = prompt_input((source / RUNNER).read_bytes(), condition).decode()
    else:
        preceding = []
        for file in CSV[:CSV.index(task) + 1]:
            path = source / file.path
            preceding.append(f"Source {file.path}\n{path.read_text(encoding='utf-8') if path.is_file() else '(absent)'}")
        response = (PROJECT / "response.md").read_text(encoding="utf-8")
        prompt = (CSV_CONTRACT + f"\nCurrent task: {task.instruction}\nOnly change {task.path}.\n\n"
                  + "\n\n".join(preceding) + "\n\n" + response
                  + '\nIf the approved file is absent, use an edit entry of the form '
                    '{"op":"create","path":"<approved path>","content":"<full file contents>"}.')
    if feedback:
        prompt += ("\n\nRepair the first issue below using the supplied current source. Preserve the task scope.\n"
                   f"Case: {feedback['case']}\nExpected: {feedback['expected']}\nObserved: {feedback['observed']}\n")
    return prompt


def verify(profile, target, group, count, seconds):
    verifier = VERIFIER if profile == "vibe" else CSV_VERIFIER
    args = ["--group", group, "--details"] if profile == "vibe" else [group]
    status, output, diagnostic = run_isolated(target, verifier, args, seconds)
    if status is None:
        return {"status": "timeout", "diagnostic": diagnostic}
    try:
        details = json.loads(output, object_pairs_hook=unique_keys)
        failures = details.pop("failures")
        sample = details.pop("sample", None)
        if (not isinstance(failures, list) or len(failures) != details["failed"]
                or any(not isinstance(item, dict) or not isinstance(item.get("case"), str)
                       or not isinstance(item.get("observed"), str) for item in failures)):
            raise ValueError
        result = check_counts(group, count, json.dumps(details), status)
        if profile == "vibe":
            for item in failures:
                item["expected"] = VIBE_EXPECTED.get(item["case"], "the pinned original runner behavior")
        elif any(not isinstance(item.get("expected"), str) for item in failures):
            raise ValueError
        if profile == "csv" and group == "tests" and result["status"] == "passed":
            if not isinstance(sample, dict) or any(not isinstance(sample.get(key), str) for key in ("input", "output")):
                raise ValueError
        result.update(failures=failures, sample=sample)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        result = {"status": "verifier_error", "exit_code": status}
    return {**result, "diagnostic": diagnostic}


def expected_baseline(receipts):
    original, contract = (receipts[group] for group in CHECKS)
    return (original["status"] == "passed" and original["passed"] == 8
            and contract["status"] == "failed" and contract["passed"] == 5
            and {item["case"] for item in contract["failures"]} == BASELINE_CASES)
