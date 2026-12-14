"""Validate a pinned plan and run its declarative Python CLI checks."""

from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath
import re
import time

from .m2 import MAX_PROMPT_BYTES, check_snapshot
from .plan_feedback import repair_notes, source_location
from .project001 import ROOT, unique_keys
from .sandbox import run_isolated


PLAN_FILE = ".hybrid/plan.json"
STATE = ".hybrid/state.md"
LOG = ".hybrid/diagnostics.jsonl"
CODER_GUIDE = ROOT / "docs/local-coder.md"
VERIFIER = Path(__file__).with_name("plan_probe.py")
LIMITS = {"candidate_submissions": 3, "format_retries": 2, "max_tokens": 16384,
          "elapsed_seconds": 600, "automatic_frontier_requests": 0}


@dataclass(frozen=True)
class Task:
    id: str
    objective: str
    context: tuple[str, ...]
    write_paths: tuple[str, ...]
    checks: tuple[str, ...]


@dataclass(frozen=True)
class Plan:
    milestone: str
    design: dict[str, str]
    acceptance: dict[str, str]
    tasks: tuple[Task, ...]
    checks: dict[str, dict]
    review: str

    @property
    def write_paths(self):
        return sorted({path for task in self.tasks for path in task.write_paths})

    @property
    def notes_path(self):
        return f"docs/implemented/{self.milestone}.md"


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("Use a simple milestone, task, criterion or check identifier.")
    return value


def path_name(value):
    if (not isinstance(value, str) or not value or "\\" in value or any(ord(c) < 32 for c in value)):
        raise ValueError("Expected a canonical repository-relative file path.")
    path = PurePosixPath(value)
    if (not path.parts or path.is_absolute() or path.as_posix() != value
            or any(part.casefold() in ("..", ".git", ".gitmodules", ".gitattributes") for part in path.parts)):
        raise ValueError("Expected a canonical repository-relative file path.")
    return value


def fields(obj, required):
    expected = set(required.split())
    if not isinstance(obj, dict):
        raise ValueError(f"Expected an object with fields {required}.")
    if obj.keys() != expected:
        missing = ", ".join(sorted(expected - obj.keys())) or "none"
        unknown = ", ".join(sorted(obj.keys() - expected)) or "none"
        raise ValueError(f"Missing fields: {missing}. Unknown fields: {unknown}.")
    return obj


def distinct(values, convert, *, nonempty=True):
    if not isinstance(values, list) or (nonempty and not values):
        raise ValueError("Expected a list of distinct plan values.")
    items = tuple(convert(item) for item in values)
    if len(set(items)) != len(items):
        raise ValueError("Duplicate plan value.")
    return items


def text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected nonempty plan text.")
    value.encode("utf-8")
    return value


def indexed(entries, required):
    if not isinstance(entries, list) or not entries:
        raise ValueError("Expected a nonempty list of plan entries.")
    index = {}
    for item in entries:
        fields(item, required)
        key = identifier(item["id"])
        if key in index:
            raise ValueError(f"Duplicate plan identifier {key}.")
        index[key] = item
    return index


def read_pinned(base, relative):
    try:
        return (base / relative).read_text(encoding="utf-8")
    except (FileNotFoundError, IsADirectoryError) as error:
        raise ValueError(f"{relative} must be a file committed to the selected remote revision.") from error
    except UnicodeDecodeError as error:
        raise ValueError(f"{relative} must be UTF-8 text.") from error


def parse_json(data, name):
    try:
        return json.loads(data, object_pairs_hook=unique_keys)
    except json.JSONDecodeError as error:
        raise ValueError(f"{name} has invalid JSON at line {error.lineno}, column {error.colno}.") from error
    except ValueError as error:
        raise ValueError(f"{name}: {error}") from error


def fixture(base, relative):
    path = path_name(relative)
    if not path.startswith(".hybrid/checks/"):
        raise ValueError("Trusted CLI fixtures must be under .hybrid/checks/.")
    return cli_fixture(parse_json(read_pinned(base, path), path))


def cli_fixture(spec):
    fields(spec, "entrypoint cases")
    entry = path_name(spec["entrypoint"])
    if entry.split("/")[0].casefold() == ".hybrid" or not entry.endswith(".py"):
        raise ValueError("Choose a Python file outside the plan directory for the CLI check.")
    cases = indexed(spec["cases"], "id args stdin stdout stderr exit")
    for case in cases.values():
        if (type(case["exit"]) is not int or not 0 <= case["exit"] <= 125
                or not isinstance(case["args"], list)
                or any(not isinstance(arg, str) or "\0" in arg for arg in case["args"])
                or any(not isinstance(case[key], str) for key in ("stdin", "stdout", "stderr"))):
            raise ValueError("CLI cases need a string argument list, text streams, and an expected exit code.")
        for string in (*case["args"], case["stdin"], case["stdout"], case["stderr"]):
            string.encode("utf-8")
    return {"entrypoint": entry, "cases": tuple(cases.values())}


def _load_plan(base):
    raw = parse_json(read_pinned(base, PLAN_FILE), PLAN_FILE)
    fields(raw, "version milestone design_docs acceptance tasks checks review")
    if type(raw["version"]) is not int or raw["version"] != 1 or raw["review"] not in ("mechanical", "targeted"):
        raise ValueError("Use plan version 1 and a mechanical or targeted review policy.")
    design = {path: text(read_pinned(base, path))
              for path in distinct(raw["design_docs"], path_name)}
    if any(path.casefold().startswith(".hybrid/checks/") or path.casefold() in (PLAN_FILE, STATE, LOG)
           for path in design):
        raise ValueError("Design docs must be separate from the plan, local progress and check fixtures.")
    acceptance = {key: text(item["requirement"])
                  for key, item in indexed(raw["acceptance"], "id requirement").items()}
    checks = {}
    covered = set()
    for key, item in indexed(raw["checks"], "id profile fixture covers").items():
        if item["profile"] != "python-cli":
            raise ValueError("The built-in trusted check profile is python-cli.")
        covers = distinct(item["covers"], identifier)
        if not set(covers) <= acceptance.keys():
            raise ValueError("Check coverage refers to an unknown criterion.")
        try:
            checks[key] = {**fixture(base, item["fixture"]), "covers": covers}
        except ValueError as error:
            raise ValueError(f"Check {key}: {error}") from error
        covered.update(covers)
    if covered != acceptance.keys():
        raise ValueError("Every acceptance criterion needs milestone check coverage.")
    tasks = []
    for key, item in indexed(raw["tasks"], "id objective context write_paths checks").items():
        context = distinct(item["context"], path_name, nonempty=False)
        paths = distinct(item["write_paths"], path_name)
        if any(path in design or path.split("/")[0].casefold() in (".hybrid", ".github") for path in paths):
            raise ValueError("Worker write paths cannot include design, plan, check, or workflow files.")
        if any(path.split("/")[0].casefold() == ".hybrid" for path in context):
            raise ValueError("Worker context cannot include plan or check files.")
        task_checks = distinct(item["checks"], identifier)
        if not set(task_checks) <= checks.keys():
            raise ValueError("Task refers to an unknown trusted check.")
        tasks.append(Task(key, text(item["objective"]), context, paths, task_checks))
    plan = Plan(identifier(raw["milestone"]), design, acceptance, tuple(tasks), checks, raw["review"])
    paths = set(plan.write_paths)
    notes = base / plan.notes_path
    if (any(p.casefold() == "docs/implemented" or p.casefold().startswith("docs/implemented/") for p in paths) or
            any(parent.is_file() or parent.relative_to(base).as_posix() in paths
                for parent in (notes.parent, notes.parent.parent))):
        raise ValueError(f"Reserve {plan.notes_path} for the controller. Use a fresh milestone ID.")
    for path in paths:
        if (base / path).is_dir() or any(parent.as_posix() in paths or (base / parent).is_file()
                                         for parent in PurePosixPath(path).parents):
            raise ValueError("Worker write paths must name files with directory parents.")
    available = {path.relative_to(base).as_posix() for path in base.rglob("*") if path.is_file()}
    for task in plan.tasks:
        if missing := next((path for path in task.context if path not in available and path not in task.write_paths), None):
            raise ValueError(f"Task {task.id} refers to unavailable context {missing}. Commit it or move its creating task earlier.")
        available.update(task.write_paths)
        for group in task.checks:
            entry = plan.checks[group]["entrypoint"]
            if entry not in available:
                raise ValueError(f"Task {task.id} runs check {group} before {entry} is available.")
    for group, check in plan.checks.items():
        if check["entrypoint"] not in available:
            raise ValueError(f"Final check {group} uses unavailable entrypoint {check['entrypoint']}.")
    return plan


def load_plan(base, *, pinned=False):
    try:
        # A working checkout can contain ignored progress files. A Git export cannot.
        if pinned and any((base / path).exists() for path in (STATE, LOG)):
            raise ValueError(f"Keep {STATE} and {LOG} untracked for local progress.")
        return _load_plan(base)
    except (ValueError, RecursionError) as error:
        raise ValueError(f"Invalid plan at {PLAN_FILE}: {error}") from error


def prompt_for(plan, task, source, feedback):
    criteria = dict.fromkeys(criterion for check in task.checks for criterion in plan.checks[check]["covers"])
    parts = [f"Milestone {plan.milestone}. Task {task.id}. Step {plan.tasks.index(task) + 1} of {len(plan.tasks)}.\n{task.objective}",
             "The design covers the whole milestone. Implement only this task. Other steps are handled separately.",
             "Allowed files: " + ", ".join(task.write_paths),
             "Acceptance\n" + "\n".join(f"{key} {plan.acceptance[key]}" for key in criteria)]
    parts.extend(f"Design {path}\n{content}" for path, content in plan.design.items())
    sources = {}
    for path in dict.fromkeys((*task.context, *task.write_paths)):
        file = source / path
        sources[path] = file.read_text(encoding="utf-8") if file.is_file() else "(absent)"
        parts.append(f"Source {path}\n" + sources[path])
    if feedback:
        parts.append(f"Repair the first issue.\nCase: {feedback['case']}\nExpected: {feedback['expected']}\n"
                     f"Observed: {feedback['observed']}")
    parts.append(CODER_GUIDE.read_text(encoding="utf-8"))
    if feedback:
        # Hints must never crowd out the current source, failure or edit rules.
        room = min(1400, MAX_PROMPT_BYTES - len("\n\n".join(parts).encode()))
        if room <= 0:
            return "\n\n".join(parts)
        notes = list(repair_notes(feedback, sources, task.write_paths, "\n".join(plan.design.values())))
        paths = [p for p in task.write_paths if p.endswith(".py") and (source / p).is_file()]
        if paths and (feedback.get("pattern") or "TypeError:" in feedback["observed"]):
            code, output, _ = run_isolated(source, VERIFIER, ["--inspect", *paths], 2, hide_plan=True)
            if code == 0:
                notes.extend(output.decode(errors="replace").splitlines())
        for note in notes:
            size = len(note.encode()) + 2
            if size <= room:
                parts.insert(-1, note)
                room -= size
    return "\n\n".join(parts)


def diagnostic_excerpt(stderr):
    # A custom exception may have no Error or Exception suffix. Drop its
    # traceback too, including any source lines from the private harness.
    _, trace, tail = stderr.rpartition("Traceback (most recent call last):")
    if trace:
        message = re.search(r"(?m)^\S", tail)
        stderr = tail[message.start():] if message else "Python traceback without an exception message."
    # A long assertion often ends in a dump of HTML. Keep the exception
    # message and first difference instead of sending only the dump's tail.
    exceptions = list(re.finditer(r"(?m)^[\w.]+(?:Error|Exception)(?=:|$)", stderr))
    if exceptions:
        message = stderr[exceptions[-1].start():]
        difference = message.find("\nFirst differing element")
        if difference > 360:
            return message[:360] + " … " + message[difference:difference + 200]
        return message[:560]
    if len(stderr) > 560:
        return stderr[:280] + " … " + stderr[-280:]
    return stderr


def validate_receipt(group, profile, digest, result, *, partial=False):
    """Only completed cases of this pinned group can be reused."""
    if result.get("candidate_sha256") != digest:
        raise ValueError("Saved check targets another candidate.")
    ran, failures = result.get("ran"), result.get("failures")
    cases = profile["cases"]
    if (type(ran) is not int or not 0 < ran <= len(cases) or not isinstance(failures, list)
            or result.get("passed") != ran - len(failures)):
        raise ValueError(f"Inconsistent case counts for {group}.")
    names = {f"{group}/{case['id']}" for case in cases[:ran]}
    for failure in failures:
        name = failure["case"].split(" with args", 1)[0]
        if name not in names:
            raise ValueError(f"Inconsistent failing cases for {group}.")
        names.remove(name)
    status = "failed" if failures else "passed"
    if partial and ran < len(cases):
        status = "checking"
    if result.get("status") != status or (not partial and ran < len(cases)):
        raise ValueError(f"Incomplete or inconsistent result for {group}.")


def run_checks(journal, plan, target, digest, groups, results, deadline, *, view=None):
    index = len(journal.data.get("tasks_done", []))
    task = plan.tasks[index] if index < len(plan.tasks) else None
    allowed = (*task.context, *task.write_paths) if task else ()
    for group in groups:
        profile = plan.checks[group]
        completed = 0
        failures = []
        if group in results:
            result = results[group]
            validate_receipt(group, profile, digest, result, partial=True)
            if result["status"] != "checking":
                continue
            completed = result["ran"]
            failures = list(result["failures"])
        check_snapshot(target, digest)
        journal.data.update(state="CHECKING", current_check=group)
        journal.save()
        suffix = f" from case {completed + 1}" if completed else ""
        print(f"Checking {group}{suffix}", flush=True)
        for ran, case in enumerate(profile["cases"][completed:], completed + 1):
            remaining = deadline - time.time()
            name = f"{group}/{case['id']}"
            if remaining <= 0:
                journal.block("check_deadline", f"Round deadline expired before {name}.")
                return False
            started = time.monotonic()
            if "program" in case:
                from .brief_tests import run_program
                exit_code, stdout, stderr = run_program(view or target, case, min(10, remaining))
            else:
                entry = case.get("entrypoint", profile["entrypoint"])
                exit_code, stdout, stderr = run_isolated(view or target, VERIFIER, [entry, *case["args"]],
                                                         min(10, remaining), input_data=case["stdin"].encode(), hide_plan=True)
            if journal.data.get("binding", {}).get("mode") == "brief":
                row = journal.data
                row["verifier_seconds"] = row.get("verifier_seconds", 0) + time.monotonic() - started
            if exit_code is None:
                if remaining < 10:
                    journal.block("check_deadline", f"Round deadline expired during {name}.")
                else:
                    journal.block("check_timeout", f"Timed out at {name}.")
                return False
            if stderr.startswith(("bwrap:", "prlimit:")) or stderr == "Isolated verifier exceeded its output limit.":
                journal.block("check_verifier_error", f"The sandbox could not provide valid evidence for {group}/{case['id']}.")
                return False
            if (exit_code, stdout, stderr) != (case["exit"], case["stdout"].encode(), case["stderr"]):
                failure = {"case": f"{group}/{case['id']} with args {case['args']!r} and stdin {case['stdin'][:200]!r}",
                           "expected": f"exit {case['exit']}, stdout {case['stdout'][:220]!r}, stderr {case['stderr'][:220]!r}",
                           "observed": f"exit {exit_code}, stdout {stdout[:220]!r}, stderr {diagnostic_excerpt(stderr)!r}"}
                if "program" in case and exit_code == 0:
                    failure["harness_output"] = True
                if location := source_location(stderr, allowed):
                    failure["location"] = location
                failures.append(failure)
            complete = ran == len(profile["cases"])
            status = ("failed" if failures else "passed") if complete else "checking"
            results[group] = {"status": status, "passed": ran - len(failures), "ran": ran,
                              "failures": list(failures), "candidate_sha256": digest}
            if not complete:
                journal.save()
        check_snapshot(target, digest)
        journal.data.pop("current_check", None)
        journal.data.pop("incomplete_failures", None)
        journal.save()
    return True
