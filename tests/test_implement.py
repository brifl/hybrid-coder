from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from hybrid_coder.implement import implement, status
from hybrid_coder.live_worker import save_receipt
from hybrid_coder.plan_git import publish_commit
from hybrid_coder.project001 import sha


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True, stderr=subprocess.PIPE).strip()


def create(path, code):
    return {"kind": "edit", "edits": [{"op": "create", "path": path, "content": code}]}


class Worker:
    def __init__(self, root, replies):
        self.identity = {"origin_digest": sha(str(root).encode()), "model": "fixture-qwen"}
        self.replies = iter(replies)
        self.prompts = []

    def generate(self, prompt, seed, output, timeout, lease):
        self.prompts.append(prompt)
        body = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(next(self.replies))}}]}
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

    def plan(self, *, review="mechanical", final_output="ok\n"):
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
