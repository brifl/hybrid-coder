"""The trusted Project 001 profile, prompt inputs, and scripted responses."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "projects/001-vibe-handoff"
VERIFIER = PROJECT / "verify.py"
BASE = "1a68f8fcaaf5a322a899e43cf3d85f4690a2a455"
RUNNER = ".codex/skills/vibe-run/scripts/vibe_run.py"
EXPORT_PATHS = (RUNNER, "tools", "prompts/template_prompts.md", "tests/workflow/test_vibe_run.py")
CHECKS = {"vibe-001-original": (8, ["A5"]), "vibe-001-contract": (10, ["A1", "A2", "A3", "A4"])}
SCRIPTS = ("repair", "malformed", "out-of-scope", "blocked")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def load_manifest(path):
    data = path.read_bytes()
    task = json.loads(data, object_pairs_hook=unique_keys)
    expected = {
        "version": 1, "id": "vibe-executor-report", "checkpoint": "001", "depends_on": [],
        "target": {"repository": "brifl/coding-agent-orchestration", "base_commit": BASE},
        "context": [RUNNER], "write_paths": [RUNNER], "review": "targeted",
        "checks": [{"id": check, "covers": covers} for check, (_, covers) in CHECKS.items()],
    }
    if not isinstance(task, dict) or type(task.get("version")) is not int:
        raise ValueError("Expected the version 1 Project 001 manifest.")
    for field, value in expected.items():
        if task.get(field) != value:
            raise ValueError(f"Unsupported Project 001 manifest field: {field}")
    if task.keys() != expected.keys() | {"objective", "acceptance", "non_goals", "limits"}:
        raise ValueError("Unexpected or missing Project 001 manifest fields.")
    if not isinstance(task["objective"], str) or not task["objective"].strip():
        raise ValueError("Expected a task objective.")
    acceptance = task["acceptance"]
    if (not isinstance(acceptance, list) or len(acceptance) != 5
            or any(not isinstance(item, dict) or item.keys() != {"id", "requirement"}
                   or item["id"] != f"A{index}" or not isinstance(item["requirement"], str)
                   or not item["requirement"].strip() for index, item in enumerate(acceptance, 1))):
        raise ValueError("Expected acceptance criteria A1 through A5.")
    if not isinstance(task["non_goals"], list) or not all(isinstance(item, str) for item in task["non_goals"]):
        raise ValueError("Expected a list of non-goals.")
    limits = task.get("limits")
    maximums = {"candidate_submissions": 3, "elapsed_seconds": 600, "automatic_frontier_requests": 0}
    if (not isinstance(limits, dict) or limits.keys() != maximums.keys()
            or any(type(limits[key]) is not int or not min(1, maximum) <= limits[key] <= maximum
                   for key, maximum in maximums.items())):
        raise ValueError("Invalid Project 001 limits.")
    return task, sha(data)


def prompt_input(source, condition):
    prompt = (PROJECT / "prompt.md").read_bytes()
    response = (PROJECT / "response.md").read_bytes()
    parts = [prompt.rstrip()]
    if condition == "guided":
        parts.append((PROJECT / "guidance.md").read_bytes().rstrip())
    parts.append(f"Source: {RUNNER}".encode() + b"\n\n" + source)
    parts.append(response.rstrip())
    return b"\n\n".join(parts) + b"\n"


def scripted_response(script):
    if script == "malformed":
        return b'{"kind":"edit","edits":['
    if script == "blocked":
        return json.dumps({"kind": "blocked", "reason": "The fixture reports a missing decision.",
                           "question": "May the task proceed?"}).encode()

    edits = [
        {"path": RUNNER, "before": "            found = line",
         "after": "            if found is not None:\n"
                  '                raise RuntimeError("executor emitted multiple LOOP_RESULT lines on stdout.")\n'
                  "            found = line"},
        {"path": RUNNER, "before": '(p.stdout or "") + "\\n" + (p.stderr or "")',
         "after": 'p.stdout or ""'},
    ]
    if script == "out-of-scope":
        edits.append({"path": "tools/agentctl.py", "before": "#", "after": "# changed"})
    return json.dumps({"kind": "edit", "edits": edits}).encode()
