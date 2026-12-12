"""Exercise the real controller, Ruff and Git with deterministic model and verifier responses."""

import json
import os
import unittest
from unittest.mock import patch

import test_implement as fixtures
from hybrid_coder.implement import implement
from hybrid_coder.live_worker import WorkerError
from hybrid_coder.plan_git import GitError, publish_commit
from hybrid_coder.progress import LOG, STATE
from hybrid_coder.quality import QualityError, clean_text
from hybrid_coder.start import launch_plan
from hybrid_coder.smoke import smoke
from hybrid_coder.workspace import decode_response


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ImplementTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.checkout = self.fixture.checkout
        self.remote = self.fixture.remote
        self.state = self.checkout / STATE
        self.log = self.checkout / LOG
        self.enterContext(patch("hybrid_coder.implement.check_environment"))
        self.probe = self.enterContext(
            patch("hybrid_coder.plan.run_isolated", return_value=(0, b"ok\n", ""))
        )

    def launch(self, replies, push=True):
        self.worker = fixtures.Worker(self.fixture.root, replies)
        return implement(self.checkout, "main", None, push, lambda: self.worker)

    def test_repairs_notes_and_final_tree(self):
        self.fixture.plan()
        seen = []

        def check(target, verifier, args, timeout, **kwargs):
            seen.append((target / "tools/say.py").read_bytes())
            self.assertIn("Controller", self.state.read_text())
            return (0, b"wrong\n" if len(seen) == 1 else b"ok\n", "")

        self.probe.side_effect = check
        first = fixtures.create("tools/say.py", "print( 'bad' )\r\n")
        first["documentation"] = "Superseded draft"
        fix = fixtures.replace("bad", "ok")
        fix.update(
            documentation="Prints ok on one line.", confusion="Does the UI need a trailing newline?"
        )
        replies = [None, fixtures.create("tools/say.py", "print(missing)"), first, fix]
        work, row = self.launch(replies)
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertIn("F821", self.worker.prompts[2])
        self.assertIn("last proposal was not applied", self.worker.prompts[2])
        self.assertIn("task/result", self.worker.prompts[3])
        self.assertEqual(
            seen, [b"print( 'bad' )\r\n", b"print( 'ok' )\r\n", b'print("ok")\n', b'print("ok")\n']
        )
        self.assertIn("Frontier", self.state.read_text())
        self.assertIn(row["commit"], self.state.read_text())
        notes = fixtures.git(self.remote, "show", f"main:{row['notes']}")
        self.assertIn("Prints ok on one line.", notes)
        self.assertIn("tools/say.py", notes)
        self.assertNotIn("Superseded draft", notes)
        self.assertNotIn("trailing newline", notes)
        self.assertIn(row["notes"], (work / "candidate.diff").read_text())
        self.assertEqual(fixtures.git(self.checkout, "status", "--porcelain"), "")
        paths = fixtures.git(self.remote, "ls-tree", "-r", "--name-only", "main").splitlines()
        self.assertNotIn(LOG, paths)
        self.assertNotIn(STATE, paths)
        records = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(
            [r["event"] for r in records],
            ["output_limit", "quality", "case_failed", "confusion", "recovered"],
        )
        self.assertEqual(records[-1]["previous_failure"], 3)
        self.assertEqual(records[2]["case"], "task/result")
        self.assertIn("prompt_sha256", records[1])
        before = self.log.read_bytes()
        self.assertEqual(self.launch([])[1], row)
        self.assertEqual(self.log.read_bytes(), before)

    def test_auto_fixed_issue_remains_visible_without_another_call(self):
        self.fixture.plan()
        _, row = self.launch([fixtures.create("tools/say.py", "import sys\nprint('ok')\n")])
        self.assertEqual(row["submissions"], 1)
        event = json.loads(self.log.read_text())
        self.assertEqual((event["event"], event["rules"]), ("lint_autofix", ["F401"]))
        self.assertNotIn("import sys", fixtures.git(self.remote, "show", "main:tools/say.py"))

    def test_lost_ack_logged_even_when_remote_confirms_push(self):
        self.fixture.plan()

        def lost_ack(*args):
            publish_commit(*args)
            raise GitError("Lost acknowledgement")

        with patch("hybrid_coder.implement.publish_commit", side_effect=lost_ack):
            _, row = self.launch([fixtures.create("tools/say.py", "print('ok')")])
        self.assertEqual(row["state"], "PUBLISHED")
        events = [json.loads(line)["event"] for line in self.log.read_text().splitlines()]
        self.assertEqual(events, ["push_error", "push_confirmed_after_error"])

    def test_release_failure_stops_push_and_routes_to_frontier(self):
        base = self.fixture.plan(final_output="secret case input\n")
        _, row = self.launch([fixtures.create("tools/say.py", "print('ok')")])
        self.assertEqual(row["outcome"], "final_checks")
        self.assertEqual(fixtures.git(self.remote, "rev-parse", "main"), base)
        self.assertIn("Frontier", self.state.read_text())
        self.assertIn("final_case_failed", self.log.read_text())
        self.assertNotIn("secret case input", self.log.read_text())

    def test_failed_case_stays_visible_when_next_case_times_out(self):
        self.fixture.plan()
        path = self.checkout / ".hybrid/checks/task.json"
        cases = json.loads(path.read_text())
        cases["cases"].append({**cases["cases"][0], "id": "timeout"})
        path.write_text(json.dumps(cases))
        fixtures.git(self.checkout, "commit", "-am", "Exercise incomplete checks")
        fixtures.git(self.checkout, "push", "origin", "main")
        self.probe.side_effect = [(0, b"bad", ""), (None, b"", "timeout")]
        _, row = self.launch([fixtures.create("tools/say.py", "print('ok')")])
        self.assertEqual(row["outcome"], "check_timeout")
        self.assertEqual(row["attempts"][0]["checks"], {})
        self.assertIn("task/result", self.log.read_text())
        self.assertIn("task/timeout", self.log.read_text())

    def test_missing_documentation_retried_and_scope_protected(self):
        self.fixture.plan()
        edit = fixtures.create("tools/say.py", "print('ok')")
        del edit["documentation"]
        _, row = self.launch([edit, fixtures.create("docs/implemented/say.md", "bypass")])
        self.assertIn("documentation", self.worker.prompts[-1])
        self.assertEqual(row["outcome"], "out_of_scope")
        self.assertIn("Frontier", self.state.read_text())
        self.assertNotIn("commit", row)

    def test_worker_blocker_is_visible_and_redacted(self):
        self.fixture.plan()
        with patch.dict(os.environ, {"GITHUB_TOKEN": "SECRET_VALUE"}):
            _, row = self.launch(
                [{"kind": "blocked", "reason": "SECRET_VALUE", "question": "Which timezone?"}]
            )
        self.assertEqual(row["outcome"], "worker_blocked")
        for path in (self.state, self.log):
            self.assertIn("Which timezone?", path.read_text())
            self.assertNotIn("SECRET_VALUE", path.read_text())

    def test_interrupt_then_resume_without_duplicate_call(self):
        self.fixture.plan()

        def interrupt(*args, **kwargs):
            self.assertIn("Qwen", self.state.read_text())
            raise KeyboardInterrupt

        with (
            patch.object(fixtures.Worker, "generate", side_effect=interrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.launch([])
        self.assertIn("Human", self.state.read_text())
        self.assertIn("INTERRUPTED", self.log.read_text())
        self.assertEqual(self.launch([])[1]["outcome"], "request_uncertain")

    def test_respects_existing_manual_files_and_no_writes_through_symlinks(self):
        self.fixture.plan()
        self.state.write_text("Handwritten")
        with self.assertRaisesRegex(ValueError, "manual"):
            self.launch([])
        self.assertEqual(self.state.read_text(), "Handwritten")
        self.log.symlink_to(self.state)
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            self.launch([])

    def test_dirty_checkout_leaves_local_edits_and_records_handoff(self):
        self.fixture.plan()
        manual = self.checkout / "design.md"
        manual.write_text("My work")
        with self.assertRaisesRegex(ValueError, "local changes"):
            launch_plan(str(self.remote), self.checkout, "main")
        self.assertEqual(manual.read_text(), "My work")
        self.assertIn("Next up · Human", self.state.read_text())
        self.assertIn("launch_error", self.log.read_text())

    def test_smoke_runs_both_tasks_and_replays_against_private_remote(self):
        # Synthetic responses and synthetic checks. No endpoint or existing checkout.
        worker = fixtures.Worker(
            self.fixture.root,
            [
                fixtures.create("duration.py", "print(125)"),
                fixtures.create("total_duration.py", "print(727)"),
            ],
        )
        self.probe.side_effect = [
            (0, b"125\n", ""),
            (2, b"", "invalid duration\n"),
            (0, b"727\n", ""),
            (2, b"", "invalid duration\n"),
        ] * 2 + [(0, b"65\n", "")]
        self.enterContext(patch.dict(os.environ, {"GITHUB_TOKEN": "fixture"}))
        self.enterContext(patch("hybrid_coder.smoke.load_env"))
        self.enterContext(patch("hybrid_coder.implement.settings"))
        self.enterContext(patch("hybrid_coder.implement.LiveWorker", return_value=worker))
        self.enterContext(patch("tempfile.tempdir", str(self.fixture.root)))
        self.assertEqual(smoke(), 0)
        self.assertEqual(len(worker.prompts), 2)
        self.assertEqual(os.environ["GIT_ALLOW_PROTOCOL"], "file")
        self.assertNotIn("GITHUB_TOKEN", os.environ)
        self.assertEqual(self.probe.call_count, 9)

    def test_preflight_failure_and_review(self):
        self.fixture.plan(review="targeted")
        with patch("hybrid_coder.implement.check_tool", side_effect=WorkerError("Missing Ruff")):
            self.launch([])
        self.assertIn("Human", self.state.read_text())
        self.assertIn("ENVIRONMENT_BLOCKED", self.log.read_text())
        _, row = self.launch([fixtures.create("tools/say.py", "print('ok')")])
        self.assertEqual(row["state"], "IN_REVIEW")
        self.assertIn("Frontier", self.state.read_text())
        self.assertNotIn("publication", row)


class FormattingTests(unittest.TestCase):
    def test_idempotent_and_limited_to_known_text_files(self):
        original = b"import sys\r\nprint(  'ok' )\r"
        output = clean_text("a.py", original)
        self.assertEqual(output, b'print("ok")\n')
        self.assertEqual(clean_text("a.py", output), output)
        self.assertEqual(clean_text("a.md", b"x  \r\ny"), b"x  \ny\n")
        self.assertEqual(clean_text("blob.bin", original), original)
        self.assertEqual(clean_text("blob.txt", b"\x00\r\n"), b"\x00\r\n")
        with self.assertRaisesRegex(QualityError, "F821"):
            clean_text("a.py", b"print(unknown)")
        with self.assertRaises(QualityError):
            clean_text("a.py", b"def hello(")

    def test_frozen_worker_does_not_accept_milestone_fields(self):
        raw = json.dumps(fixtures.create("new.py", "pass")).encode()
        with self.assertRaises(ValueError):
            decode_response(raw, ["new.py"], ["new.py"])
