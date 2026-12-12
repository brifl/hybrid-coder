from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from hybrid_coder.implement import implement, read_record, status
from hybrid_coder.live_worker import save_receipt
from hybrid_coder.plan import diagnostic_excerpt
from hybrid_coder.plan_git import publish_commit
from hybrid_coder.plan_recovery import LEGACY_LIMITS
from hybrid_coder.project001 import sha
from hybrid_coder.workspace import decode_response, unwrap_json


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True, stderr=subprocess.PIPE).strip()


def create(path, code):
    return {"kind": "edit", "edits": [{"op": "create", "path": path, "content": code}]}


def replace(before, after):
    return {"kind": "edit", "edits": [{"path": "tools/say.py", "before": before, "after": after}]}


def fenced(value):
    return "```json\n" + json.dumps(value) + "\n```"


class FenceTests(unittest.TestCase):
    def test_only_one_complete_fence_is_unwrapped_and_original_validation_still_applies(self):
        response = replace("a", "b")
        raw = fenced(response).encode()
        paths = ["tools/say.py"]
        with self.assertRaises(ValueError):
            decode_response(raw, paths)  # Frozen evaluation parser remains strict.
        for good in (raw, raw.replace(b"json", b""), b"  " + raw.replace(b"\n", b"\r\n") + b"\n"):
            self.assertEqual(decode_response(unwrap_json(good), paths), response)
        for bad in (raw + b" extra", b"intro " + raw, raw + b"\n" + raw, raw[:-1],
                    raw.replace(b"json", b"python"), raw + b" " * 65536,
                    raw.replace(b'"kind":', b'"kind":"edit","kind":'), raw.replace(b'tools/', b'../')):
            with self.subTest(prefix=bad[:20]), self.assertRaises(ValueError):
                decode_response(unwrap_json(bad), paths)


class DiagnosticTests(unittest.TestCase):
    def test_long_trace_preserves_exception_and_first_difference_without_verifier_source(self):
        trace = ("Traceback\n    private_check(x)\nAssertionError: lists differ " + "x" * 900
                 + "\nFirst differing element 7:\n'X'\n'Y'\n" + "z" * 2000)
        excerpt = diagnostic_excerpt(trace)
        self.assertTrue(excerpt.startswith("AssertionError: lists differ"))
        self.assertIn("First differing element 7", excerpt)
        self.assertNotIn("private_check", excerpt)
        self.assertLess(len(excerpt), 600)


class Worker:
    def __init__(self, root, replies):
        self.identity = {"origin_digest": sha(str(root).encode()), "model": "fixture-qwen"}
        self.replies = iter(replies)
        self.prompts = []

    def generate(self, prompt, seed, output, timeout, lease):
        self.prompts.append(prompt)
        reply = next(self.replies)
        text = reply if isinstance(reply, str) else json.dumps(reply)
        body = {"choices": [{"finish_reason": "length" if reply is None else "stop", "message": {"content": text}}]}
        save_receipt(output, {"status": "received", "body": json.dumps(body)})


@unittest.skipUnless(Path("/usr/bin/bwrap").is_file(), "Bubblewrap required for plan integration tests")
class ImplementTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.checkout = self.root / "checkout"
        self.remote = self.root / "remote.git"
        git(self.root, "init", "--bare", str(self.remote))
        git(self.root, "init", "--initial-branch=main", str(self.checkout))
        git(self.checkout, "config", "user.name", "Fixture")
        git(self.checkout, "config", "user.email", "fixture@localhost")
        git(self.checkout, "remote", "add", "origin", str(self.remote))
        git(self.checkout, "commit", "--allow-empty", "-m", "Initial fixture")
        self.ancestor = git(self.checkout, "rev-parse", "HEAD")
        self.enterContext(patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root / "state")}))

    def plan(self, *, review="mechanical", final_output="ok\n", predecessor=False):
        checks = self.checkout / ".hybrid/checks"
        checks.mkdir(parents=True)
        for check, expected in (("task", "ok\n"), ("release", final_output)):
            fixture = {"entrypoint": "tools/say.py", "cases": [
                {"id": "result", "args": [], "stdin": "", "stdout": expected, "stderr": "", "exit": 0},
            ]}
            (checks / f"{check}.json").write_text(json.dumps(fixture), encoding="utf-8")
        data = {"version": 1, "milestone": "say", "design_docs": ["design.md"], "review": review,
                "acceptance": [{"id": "A1", "requirement": "Print ok."}],
                "tasks": [{"id": "say", "objective": "Add the CLI.", "context": [],
                           "write_paths": ["tools/say.py"], "checks": ["task"]}],
                "checks": [{"id": check, "profile": "python-cli", "fixture": f".hybrid/checks/{check}.json",
                            "covers": ["A1"]} for check in ("task", "release")]}
        if predecessor:
            data["tasks"][0]["context"] = ["first.py"]
            data["tasks"].insert(0, {"id": "first", "objective": "Print ok.", "context": [],
                                     "write_paths": ["first.py"], "checks": ["first"]})
            data["checks"].append({"id": "first", "profile": "python-cli", "fixture": ".hybrid/checks/first.json",
                                   "covers": ["A1"]})
            (checks / "first.json").write_text(json.dumps({"entrypoint": "first.py", "cases": [
                {"id": "first", "args": [], "stdin": "", "stdout": "ok\n", "stderr": "", "exit": 0},
            ]}))
        (self.checkout / ".hybrid/plan.json").write_text(json.dumps(data), encoding="utf-8")
        (self.checkout / "design.md").write_text("Use the CLI contract.\n", encoding="utf-8")
        git(self.checkout, "add", ".")
        git(self.checkout, "commit", "-m", "Pin fixture plan")
        git(self.checkout, "push", "origin", "main")
        return git(self.checkout, "rev-parse", "HEAD")

    def test_push_exact_commit_and_repeat_without_worker_or_second_push(self):
        base = self.plan()
        worker = Worker(self.root, [create("tools/say.py", "from pathlib import Path\n"
                                         "assert not Path('.hybrid/checks/task.json').exists()\nprint('ok')\n")])
        work, result = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(result["state"], "PUBLISHED", result)
        self.assertEqual(git(self.remote, "rev-parse", "refs/heads/main"), result["commit"])
        self.assertEqual(git(self.remote, "rev-parse", "refs/heads/main^"), base)
        self.assertEqual(git(self.checkout, "status", "--porcelain"), "")
        self.assertEqual(result["publication"]["attempts"], 1)
        again, replay = implement(self.checkout, "main", "say", True, self.unexpected_worker)
        self.assertEqual((again, replay), (work, result))

    def test_final_check_failure_blocks_publication(self):
        base = self.plan(final_output="release mismatch\n")
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        work, result = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual((result["state"], result["outcome"]), ("BLOCKED", "final_checks"))
        self.assertTrue((work / "verified/tools/say.py").exists())
        self.assertNotIn("publication", result)
        self.assertEqual(git(self.remote, "rev-parse", "refs/heads/main"), base)
        self.assertEqual(implement(self.checkout, "main", None, True, self.unexpected_worker)[1], result)

    def test_format_retries_keep_failing_check_and_three_candidate_slots(self):
        self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('oops')\n"), None, "{} unsolicited text",
                                    replace("oops", "almost"), fenced(replace("almost", "ok"))])
        work, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertEqual([a["status"] for a in row["attempts"]], ["failed", "rejected", "rejected", "failed", "passed"])
        self.assertIn("task/result", worker.prompts[3])
        self.assertIn("Malformed worker JSON", worker.prompts[3])
        report = (work / "report.md").read_text()
        self.assertIn("Completion hit the output token limit", report)
        self.assertIn("Extra data at line 1, column 4.", report)
        self.assertNotIn("unsolicited", report)
        self.assertIn("Attempt 1 · task 0/1", report)
        self.assertIn("Attempt 5 · task 1/1 · JSON fence removed", report)
        self.assertNotIn("oops", report)

    def test_legacy_fenced_reply_recovers_with_no_calls_and_no_lost_predecessor(self):
        self.plan(predecessor=True)
        worker = Worker(self.root, [create("first.py", "print('ok')\n"), create("tools/say.py", "print('no')\n"),
                                    replace("no", "almost"), fenced(replace("almost", "ok"))])
        with patch("hybrid_coder.implement.LIMITS", LEGACY_LIMITS):
            work, old = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual((old["state"], old["tasks_done"]), ("BLOCKED", ["first"]))
        self.assertIn("ERROR: say · invalid edit response · Malformed worker JSON.", (work / "report.md").read_text())
        with self.assertRaisesRegex(ValueError, "controller changed"):
            implement(self.checkout, "main", None, True, self.unexpected_worker, retry_blocked=True)
        controller_digest = sha(json.dumps(old["binding"]["controller"], sort_keys=True).encode())
        reply = work / "attempt-04/reply.json"
        raw = reply.read_bytes()
        with patch("hybrid_coder.plan_recovery.LEGACY_CONTROLLER", controller_digest):
            reply.write_bytes(raw + b" ")
            with self.assertRaisesRegex(ValueError, "reply changed"):
                implement(self.checkout, "main", None, True, self.unexpected_worker, retry_blocked=True)
            self.assertEqual(read_record(work), old)
            reply.write_bytes(raw)
            with patch("hybrid_coder.implement.run_checks", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                implement(self.checkout, "main", None, True, self.unexpected_worker)
        _, result = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual(result["state"], "PUBLISHED")
        self.assertEqual(result["tasks_done"], ["first", "say"])
        self.assertEqual(len(result["recoveries"]), 1)
        self.assertEqual(result["submissions"], 4)
        self.assertEqual(result["attempts"][:3], old["attempts"][:3])
        self.assertEqual(result["recoveries"][0]["previous_feedback"], old["attempts"][3]["feedback"])
        self.assertEqual(reply.read_bytes(), raw)
        self.assertEqual(result["publication"]["attempts"], 1)
        self.assertEqual(result["final_checks"]["first"]["passed"], 1)

    def test_default_retry_preserves_verified_tasks_and_uses_latest_candidate(self):
        self.plan(predecessor=True)
        worker = Worker(self.root, [create("first.py", "print('ok')\n"), create("tools/say.py", "print('one')\n"),
                                    replace("one", "two"), replace("two", "three"), replace("three", "ok")])
        work, old = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual((old["state"], old["outcome"]), ("BLOCKED", "failed"))
        self.assertIn("ERROR: say · task 0/1 · task/result output mismatch", (work / "report.md").read_text())
        self.assertEqual(implement(self.checkout, "main", None, True, self.unexpected_worker, retry_blocked=False)[1], old)
        with patch("hybrid_coder.m2.time.time", return_value=old["started_at"] + 3600):
            _, result = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(result["state"], "PUBLISHED")
        self.assertEqual(result["attempts"][:4], old["attempts"])
        self.assertEqual(len(worker.prompts), 5)
        self.assertIn("print('three')", worker.prompts[-1])
        self.assertIn("task/result", worker.prompts[-1])
        self.assertEqual(implement(self.checkout, "main", None, True, self.unexpected_worker, retry_blocked=True)[1], result)

    def test_upgrade_restores_only_the_clipped_failed_case_before_resuming(self):
        self.plan(predecessor=True)
        path = self.checkout / ".hybrid/checks/task.json"
        fixture = json.loads(path.read_bytes())
        fixture["cases"].append({**fixture["cases"][0], "id": "other", "args": ["other"]})
        path.write_text(json.dumps(fixture))
        git(self.checkout, "commit", "-am", "Add a passing control case")
        git(self.checkout, "push", "origin", "main")
        bad = ("import sys\nif len(sys.argv) == 1:\n"
               "    raise AssertionError('missing heading in ' + 'x' * 900)\nprint('ok')\n")
        worker = Worker(self.root, [create("first.py", "print('ok')\n"), None, create("tools/say.py", bad),
                                    None, None, replace("len(sys.argv) == 1", "False")])
        root, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(row["state"], "BLOCKED")
        self.assertEqual(row["tasks_done"], ["first"])
        report = (root / "report.md").read_text()
        self.assertIn("Last checked candidate · task 1/2", report)
        self.assertIn("AssertionError", report)
        self.assertNotIn("missing heading", report)
        self.assertIn("AssertionError: missing heading", worker.prompts[-1])

        # Simulate the preceding controller, which only saved the tail of stderr.
        row["binding"]["controller"]["plan.py"] = "earlier"
        digest = sha(json.dumps(row["binding"]["controller"], sort_keys=True).encode())
        attempt = row["attempts"][2]
        clipped = "exit 1, stdout b'', stderr tail '" + "x" * 400 + "'"
        attempt["feedback"]["observed"] = clipped
        attempt["checks"]["task"]["failures"][0]["observed"] = clipped
        with sqlite3.connect(root / "record.sqlite3") as db:
            db.execute("UPDATE trial SET data=? WHERE id=1", (json.dumps(row),))
        with patch("hybrid_coder.plan_recovery.OPT_IN_CONTROLLER", digest), self.assertRaises(KeyboardInterrupt):
            implement(self.checkout, "main", None, True, Mock(side_effect=KeyboardInterrupt))
        pending = read_record(root)
        self.assertEqual(pending["recoveries"][-1]["diagnostic_checks"]["task"]["ran"], 1)
        self.assertIn("AssertionError: missing heading", pending["repair_diagnostics"]["3"]["observed"])
        self.assertEqual(pending["attempts"], row["attempts"])
        with patch("hybrid_coder.plan_recovery.run_checks", side_effect=AssertionError("Repeated diagnostic")):
            _, result = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertIn("AssertionError: missing heading", worker.prompts[-1])
        self.assertIn("Return the JSON edit directly", worker.prompts[-1])
        self.assertEqual(len(worker.prompts), 6)
        self.assertEqual(result["state"], "PUBLISHED")
        self.assertEqual(result["final_checks"]["task"]["passed"], 2)

    def test_fenced_scope_violation_blocks_recovery(self):
        self.plan()
        worker = Worker(self.root, [fenced(create("other.py", "pass"))])
        _, result = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(result["outcome"], "out_of_scope")
        self.assertEqual(implement(self.checkout, "main", None, True, self.unexpected_worker)[1], result)

    def test_retry_refuses_moved_remote(self):
        self.plan()
        worker = Worker(self.root, ["oops"] * 3)
        work, old = implement(self.checkout, "main", None, True, lambda: worker)
        git(self.checkout, "commit", "--allow-empty", "-m", "Advance")
        git(self.checkout, "push", "origin", "main")
        with self.assertRaisesRegex(ValueError, "remote moved"):
            implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual(read_record(work), old)

    def test_targeted_review_preserves_verified_candidate_without_pushing(self):
        base = self.plan(review="targeted")
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        _, result = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(result["state"], "IN_REVIEW")
        self.assertTrue(result["verified"])
        self.assertEqual(git(self.remote, "rev-parse", "refs/heads/main"), base)

    def test_branch_rewind_between_fetch_and_push_still_blocks(self):
        base = self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        work, verified = implement(self.checkout, "main", None, False, lambda: worker)

        def rewind(*args):
            git(self.remote, "update-ref", "refs/heads/main", self.ancestor, base)
            publish_commit(*args)

        with patch("hybrid_coder.implement.publish_commit", side_effect=rewind):
            _, result = implement(self.checkout, "main", "say", True, self.unexpected_worker)
        self.assertEqual(result["state"], "REMOTE_MOVED")
        self.assertEqual(result["commit"], verified["commit"])
        self.assertEqual(git(self.remote, "rev-parse", "refs/heads/main"), self.ancestor)
        self.assertTrue((work / "candidate.diff").exists())

    def test_durable_reply_resumes_before_applying_and_lost_push_ack_reconciles(self):
        self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        generate = worker.generate

        def interrupted(*args):
            generate(*args)
            raise KeyboardInterrupt

        with patch.object(worker, "generate", interrupted), self.assertRaises(KeyboardInterrupt):
            implement(self.checkout, "main", None, True, lambda: worker)

        def lost_ack(*args):
            publish_commit(*args)
            raise KeyboardInterrupt

        with patch("hybrid_coder.implement.publish_commit", side_effect=lost_ack), self.assertRaises(KeyboardInterrupt):
            implement(self.checkout, "main", None, True, self.unexpected_worker)
        work, record = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual(record["state"], "PUBLISHED")
        self.assertEqual(len(worker.prompts), 1)
        self.assertEqual(record["publication"]["attempts"], 1)
        with sqlite3.connect(work / "record.sqlite3") as database:
            self.assertEqual(database.execute("SELECT COUNT(*) FROM trial").fetchone()[0], 1)

    def test_environment_failure_is_reported_and_resume_reuses_pin(self):
        base = self.plan()
        with patch("hybrid_coder.implement.run_isolated", return_value=(1, b"", "bwrap: probe failed")):
            work, row = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual((row["state"], row["submissions"]), ("ENVIRONMENT_BLOCKED", 0))
        self.assertIn("Sandbox preflight failed", (work / "report.md").read_text())
        with patch("hybrid_coder.implement.fetch_head", side_effect=AssertionError("status fetched Git")):
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(status(self.checkout, "main", "say"), 0)
        self.assertIn("ENVIRONMENT_BLOCKED", output.getvalue())
        self.assertIn("implement --branch main --milestone say --push", output.getvalue())
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        resumed, row = implement(self.checkout, "main", "say", True, lambda: worker)
        self.assertEqual(resumed, work)
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertEqual(row["binding"]["base"], base)

    def test_preflight_retry_cannot_change_worker_instructions_after_a_submission(self):
        self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        with patch("hybrid_coder.implement.commit_candidate", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            implement(self.checkout, "main", None, True, lambda: worker)
        with patch("hybrid_coder.implement.run_isolated", return_value=(1, b"", "bwrap: probe failed")):
            _, row = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual((row["state"], row["submissions"]), ("ENVIRONMENT_BLOCKED", 1))
        changed = self.root / "changed.md"
        changed.write_text("Changed instructions")
        with patch("hybrid_coder.implement.CODER_GUIDE", changed), self.assertRaisesRegex(ValueError, "inputs changed"):
            implement(self.checkout, "main", None, True, self.unexpected_worker)
        _, row = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertEqual(row["submissions"], 1)

    def test_missing_design_file_names_the_pinned_path(self):
        self.plan()
        git(self.checkout, "rm", "design.md")
        git(self.checkout, "commit", "-m", "Remove plan input")
        git(self.checkout, "push", "origin", "main")
        with self.assertRaisesRegex(ValueError, "Invalid plan.*design.md must be a file committed"):
            implement(self.checkout, "main", None, True, self.unexpected_worker)

    @staticmethod
    def unexpected_worker():
        raise AssertionError("Completed inference replayed.")
