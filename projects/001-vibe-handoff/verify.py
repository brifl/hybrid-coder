"""Offline acceptance checks for a proposed VIBE executor contract.

From a disposable coding-agent-orchestration export at 1a68f8f, run
    python3 -I -B /path/to/verify.py
Use Python 3.10+ on Linux or WSL. No third-party modules are needed.
This executes the checkout's runner and tools. Run candidate code in a
disposable environment without credentials or network access. The temporary
directory keeps fixture state separate. It is not a security sandbox.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path.cwd()
RUNNER = ROOT / ".codex/skills/vibe-run/scripts/vibe_run.py"
TOOLS = ROOT / "tools"
CATALOG = ROOT / "prompts/template_prompts.md"
UPSTREAM = ROOT / "tests/workflow/test_vibe_run.py"
UPSTREAM_SHA256 = "44ad702f7b5ed61146fd960d6d62084595429f933e393d33ce6be31b8f083ffd"
GROUPS = {"vibe-001-original": "Original runner", "vibe-001-contract": "Proposed contract"}
STATE = "# STATE\n\n## Current focus\n- Stage: 2\n- Checkpoint: 2.1\n- Status: IN_PROGRESS\n"
PLAN = """# PLAN

## Stage 2 — Offline transport checks

### 2.1 — Exercise a synthetic handoff
- Objective:
  - Select a single executor report.
- Deliverables:
  - A fixture record.
- Acceptance:
  - [ ] The record has the expected origin.
- Demo commands:
  - `python3 fixture.py`
- Evidence:
  - Fixture label.
"""


def report(label):
    """Two reports can both be schema-valid while carrying different evidence."""
    focus = {"stage": "2", "checkpoint": "2.1", "status": "IN_PROGRESS"}
    fields = {**focus, "loop": "implement", "result": "blocked",
              "next_role_hint": "issues_triage"}
    item = {"item": label, "status": "N/A", "critical": False, "confidence": 1.0,
            "evidence_strength": "LOW", "evidence": "Synthetic transport fixture only"}
    detail = {"acceptance_matrix": [item], "top_findings": [],
              "state_transition": {"before": focus, "after": focus},
              "loop_result": fields}
    return "LOOP_RESULT: " + json.dumps({**fields, "report": detail})


A = report("A")
B = report("B")


class ExecutorHandoff(unittest.TestCase):
    def exercise(self, stdout, stderr="", exit_code=0, expected=None):
        with tempfile.TemporaryDirectory(prefix="vibe-fixture-") as tmp:
            target = Path(tmp)
            state_dir = target / ".vibe"
            state_dir.mkdir()
            (state_dir / "STATE.md").write_text(STATE, encoding="utf-8")
            (state_dir / "PLAN.md").write_text(PLAN, encoding="utf-8")
            (target / "prompts").mkdir()
            (target / "prompts/template_prompts.md").write_bytes(CATALOG.read_bytes())
            fixture = (
                "import sys\n"
                f"sys.stdout.write({stdout!r})\n"
                f"sys.stderr.write({stderr!r})\n"
                f"raise SystemExit({exit_code})\n"
            )
            (target / "fixture.py").write_text(fixture, encoding="utf-8")
            env = {"HOME": tmp, "PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1",
                   "PYTHONUTF8": "1"}
            settings = dict(cwd=target, capture_output=True, text=True, env=env, timeout=20)
            init = subprocess.run(
                [sys.executable, str(TOOLS / "agentctl.py"), "--repo-root", tmp,
                 "--format", "json", "next", "--workflow", "vibe-run"], **settings)
            self.assertEqual(init.returncode, 0, init.stderr[-500:])
            self.assertEqual(json.loads(init.stdout)["recommended_role"], "implement")
            receipt = state_dir / "LOOP_RESULT.json"
            before = receipt.read_bytes()
            p = subprocess.run(
                [sys.executable, str(RUNNER), "--repo-root", tmp,
                 "--runtime-tools-dir", str(TOOLS), "--max-loops", "1",
                 "--executor", shlex.join([sys.executable, "fixture.py"])], **settings)
            if expected is None:
                self.assertEqual(p.returncode, 2, "Expected a controlled rejection")
                self.assertNotIn("Traceback (most recent call last):", p.stderr)
                self.assertTrue(receipt.read_bytes() == before, "Prior receipt changed on failure")
            else:
                self.assertEqual(p.returncode, 0, p.stderr[-500:])
                saved = json.loads(receipt.read_text(encoding="utf-8"))
                self.assertEqual(saved["report"]["acceptance_matrix"][0]["item"], expected)
            return p

    def test_stdout_with_whitespace_and_logs(self):
        self.exercise("starting\n  " + A + "  \nfinished\n", expected="A")

    def test_stderr_cannot_replace_stdout(self):
        p = self.exercise(A + "\n", "diagnostic marker\n" + B + "\n", expected="A")
        self.assertIn("diagnostic marker", p.stderr)

    def test_stderr_alone_cannot_supply_a_result(self):
        self.exercise("ordinary log\n", A + "\n")

    def test_different_stdout_reports_are_ambiguous(self):
        self.exercise(A + "\n" + B + "\n")

    def test_identical_stdout_reports_are_ambiguous(self):
        self.exercise(A + "\n" + A + "\n")

    def test_invalid_prefix_line_also_counts(self):
        self.exercise("LOOP_RESULT: bad json\n" + A + "\n")

    def test_embedded_marker_in_a_log_is_ordinary_text(self):
        self.exercise(A + "\nlog said " + B + "\n", expected="A")

    def test_missing_result_is_an_error(self):
        p = self.exercise("ordinary log\n")
        self.assertIn("did not emit LOOP_RESULT line", p.stderr)

    def test_malformed_single_report_does_not_replace_receipt(self):
        p = self.exercise("LOOP_RESULT: {bad json}\n")
        self.assertIn("Invalid LOOP_RESULT payload", p.stderr)

    def test_nonzero_exit_overrides_well_formed_output(self):
        p = self.exercise(A + "\n", "error\n", exit_code=3)
        self.assertIn("executor failed (3)", p.stderr)


def original_tests():
    # These eight pinned tests need only an empty tmp_path. Keep the fixture
    # independent of pytest and refuse a changed suite instead of losing tests.
    if hashlib.sha256(UPSTREAM.read_bytes()).hexdigest() != UPSTREAM_SHA256:
        raise RuntimeError("Upstream test file differs from the pinned Git blob. Use git archive.")
    namespace = runpy.run_path(str(UPSTREAM))
    tests = unittest.TestSuite()
    for name, fn in sorted(namespace.items()):
        if name.startswith("test_") and callable(fn):
            def run(test=fn):
                with tempfile.TemporaryDirectory(prefix="vibe-original-") as tmp:
                    test(Path(tmp))

            run.__name__ = name
            tests.addTest(unittest.FunctionTestCase(run))
    if tests.countTestCases() != 8:
        raise RuntimeError("Expected eight original runner tests.")
    return tests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=GROUPS, help="Run one suite and emit its counts as JSON.")
    parser.add_argument("--details", action="store_true", help="Include named failure receipts for a single group.")
    args = parser.parse_args()
    group = args.group
    if os.name != "posix" or not __debug__:
        raise SystemExit("Use Linux or WSL with Python assertions enabled.")
    for path in (RUNNER, TOOLS / "agentctl.py", TOOLS / "prompt_catalog.py", CATALOG, UPSTREAM):
        if not path.is_file():
            raise SystemExit(f"Run from the exported orchestration root. Missing {path}")
    with tempfile.TemporaryDirectory(prefix="vibe-home-") as home:
        os.environ.clear()
        os.environ.update(HOME=home, PATH=os.defpath, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        suites = {
            "vibe-001-original": original_tests,
            "vibe-001-contract": lambda: unittest.defaultTestLoader.loadTestsFromTestCase(ExecutorHandoff),
        }
        results = []
        for check in (group,) if group else GROUPS:
            print(GROUPS[check], file=sys.stderr, flush=True)
            result = unittest.TextTestRunner(verbosity=2).run(suites[check]())
            counts = {
                "ran": result.testsRun,
                "failed": len(result.failures),
                "invalid": sum(map(len, (result.errors, result.skipped, result.expectedFailures,
                                         result.unexpectedSuccesses))),
            }
            results.append(counts)
            if group:
                if args.details:
                    counts["failures"] = [
                        {"case": case.id().rsplit(".", 1)[-1], "observed": trace.strip().splitlines()[-1][:500]}
                        for case, trace in result.failures
                    ]
                print(json.dumps({"group": group, **counts}), flush=True)
        if any(result["invalid"] for result in results):
            return 2
        return int(any(result["failed"] for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
