from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from hybrid_coder.implement import implement, read_record, status
from hybrid_coder.live_worker import save_receipt
from hybrid_coder.plan import diagnostic_excerpt, load_plan, prompt_for
from hybrid_coder.plan_feedback import failure_pattern, repair_notes, source_location, trigger_notes
from hybrid_coder.plan_git import publish_commit
from hybrid_coder.plan_recovery import LEGACY_LIMITS, PRE_NOTES_GUIDE
from hybrid_coder.project001 import sha
from hybrid_coder.sandbox import run_isolated
from hybrid_coder.workspace import decode_response, replace_spans, unwrap_json


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True, stderr=subprocess.PIPE).strip()


def create(path, code):
    return {"kind": "edit", "documentation": f"Implements the CLI in {path}.",
            "edits": [{"op": "create", "path": path, "content": code}]}


def replace(before, after):
    return {"kind": "edit", "documentation": "Corrects the CLI result.",
            "edits": [{"path": "tools/say.py", "before": before, "after": after}]}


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
            self.assertEqual(decode_response(unwrap_json(good), paths, milestone=True), response)
        for bad in (raw + b" extra", b"intro " + raw, raw + b"\n" + raw, raw[:-1],
                    raw.replace(b"json", b"python"), raw + b" " * 65536,
                    raw.replace(b'"kind":', b'"kind":"edit","kind":'), raw.replace(b'tools/', b'../')):
            with self.subTest(prefix=bad[:20]), self.assertRaises(ValueError):
                decode_response(unwrap_json(bad), paths, milestone=True)


class DiagnosticTests(unittest.TestCase):
    def test_trigger_notes_only_point_to_declared_fields(self):
        design = "A parcel has phase (queued, held), and nullable shipped_at."
        sql = "CREATE TRIGGER send AFTER UPDATE OF phase ON parcel WHEN NEW.phase = 'shipped'"
        self.assertEqual(list(trigger_notes({"f.py": "print('shipped_at')"}, design)), [])
        notes = " ".join(trigger_notes({"f.py": sql}, design))
        self.assertIn("phase (queued, held)", notes)
        self.assertNotIn("shipped_at", notes)
        valid = sql.replace("'shipped'", "'held'")
        self.assertNotIn("design lists", " ".join(trigger_notes({"f.py": valid}, design)))
        context = {"other.py": sql, "editable.py": "pass"}
        self.assertEqual(list(repair_notes({"observed": "AssertionError"}, context, ["editable.py"], design)), [])

    def test_unchanged_multiline_anchor_keeps_mixed_line_endings(self):
        original = b"a\r\nb\nc"
        self.assertEqual(replace_spans(original, replace("a\nb\nc", "a\nb\nc")["edits"]), original)

    def test_failure_streak_ignores_rejections_and_stops_on_a_different_observation(self):
        def failed(message):
            first = {"case": "cli/main", "expected": "ok", "observed": message}
            return {"status": "failed", "feedback": first, "checks": {"cli": {"failures": [first]}}}

        history = [failed("one"), failed("two"), {"status": "rejected"}, failed("two")]
        self.assertIn("2 consecutive checked candidates", failure_pattern(history))
        self.assertEqual(failure_pattern([*history, failed("one")]), "")
        self.assertEqual(failure_pattern([{"status": "rejected"}]), "")

    def test_trace_location_is_limited_to_declared_sources(self):
        trace = ('  File "/target/lib/worker.py", line 2, in entry\n'
                 '  File "/target/lib/worker.py", line 7, in parse\n'
                 '  File "/target/lib/../hidden.py", line 3, in private_case\n')
        self.assertEqual(source_location(trace, ["lib/worker.py"]), ["lib/worker.py", 7])
        self.assertIsNone(source_location(trace, ["worker.py"]))
        stderr = "Traceback (most recent call last):\n" + trace + "    private_case()\nStopIteration\n"
        self.assertEqual(diagnostic_excerpt(stderr), "StopIteration\n")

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

    def test_no_change_uses_bounded_format_allowance_and_preserves_failure(self):
        self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('bad')\n"), replace("bad", "bad"),
                                    replace("bad", "wrong"), replace("wrong", "wrong"), replace("wrong", "ok")])
        work, result = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(result["state"], "PUBLISHED")
        self.assertEqual(result["submissions"], 5)
        for number in (2, 4):
            attempt = result["attempts"][number - 1]
            self.assertEqual(attempt["feedback"]["case"], "unchanged edit")
            self.assertFalse((work / f"attempt-{number:02d}/candidate").exists())
            self.assertIn("No source changed", worker.prompts[number])
            self.assertIn("task/result", worker.prompts[number])
        self.assertEqual(result["publication"]["attempts"], 1)

    def test_rejected_anchors_preserve_three_checked_attempts_and_sql_repair_hints(self):
        self.plan()
        tools = self.checkout / "tools"
        tools.mkdir()
        (self.checkout / "design.md").write_text(
            "Each parcel has phase (queued, held), nullable shipped_at and a reminder. "
            "Clear the reminder on shipment. Keep it on ordinary changes.")
        (tools / "say.py").write_text("sql = ''\n")
        (tools / "probe.py").write_text(
            "import sqlite3\nfrom say import sql\n"
            "db = sqlite3.connect(':memory:')\ndb.executescript(sql)\n"
            "db.execute(\"INSERT INTO parcel VALUES ('queued', NULL, 1)\")\n"
            "db.execute(\"UPDATE parcel SET shipped_at = 'private-date'\")\n"
            "assert db.execute('SELECT reminder FROM parcel').fetchone() == (0,), 'shipment'\n"
            "print('ok')\n")
        for group in ("task", "release"):
            path = self.checkout / f".hybrid/checks/{group}.json"
            path.write_text(path.read_text().replace("tools/say.py", "tools/probe.py"))
        git(self.checkout, "add", ".")
        git(self.checkout, "commit", "-m", "Exercise a date-only transition")
        git(self.checkout, "push", "origin", "main")
        trigger = ("sql = (\"CREATE TABLE parcel(phase TEXT, shipped_at TEXT, reminder INTEGER); \"\n"
                   "       \"CREATE TRIGGER send AFTER UPDATE OF phase ON parcel \"\n"
                   "       \"WHEN NEW.phase = 'shipped' \"\n"
                   "       \"BEGIN UPDATE parcel SET reminder=0; END;\")")
        worker = Worker(self.root, [
            replace("missing", "unused"), replace("sql = ''", trigger),
            replace("phase", "unused"), replace("reminder=0", "reminder = 0"),
            {"kind": "edit", "documentation": "Clears the reminder on shipment.",
             "edits": [replace("UPDATE OF phase", "UPDATE OF shipped_at")["edits"][0],
                       replace("NEW.phase = 'shipped'", "OLD.shipped_at IS NULL AND NEW.shipped_at IS NOT NULL")["edits"][0]]},
        ])
        work, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertEqual([a["status"] for a in row["attempts"]], ["rejected", "failed", "rejected", "failed", "passed"])
        self.assertIn("no match", worker.prompts[1])
        self.assertIn("multiple matches", worker.prompts[3])
        for number in (1, 3):
            self.assertFalse((work / f"attempt-{number:02d}/candidate").exists())
        for prompt in worker.prompts[2:]:
            self.assertIn("AssertionError", prompt)
            self.assertIn("UPDATE OF fires only", prompt)
            self.assertIn("design lists phase (queued, held)", prompt)
            self.assertIn("shipped_at alone", prompt)
            self.assertNotIn("private-date", prompt)
            self.assertNotIn("SELECT reminder", prompt)
        self.assertIn("2 consecutive checked candidates", worker.prompts[4])
        self.assertIn("Implementation attempts left in this round: 1", worker.prompts[4])
        self.assertEqual(row["publication"]["attempts"], 1)
        self.assertEqual(implement(self.checkout, "main", None, True, self.unexpected_worker)[1], row)

    def test_missing_anchors_exhaust_format_allowance_without_publishing(self):
        base = self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('bad')")] + [replace("missing", "ok")] * 3)
        _, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual((row["reason"], row["submissions"]), ("Formatting retry budget exhausted.", 4))
        self.assertEqual(git(self.remote, "rev-parse", "main"), base)
        self.assertNotIn("publication", row)

    def test_repeated_unchanged_edits_stop_without_publishing(self):
        base = self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('bad')\n")] + [replace("bad", "bad")] * 3)
        _, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(row["outcome"], "rejected")
        self.assertEqual(row["reason"], "Formatting retry budget exhausted.")
        self.assertEqual(len(worker.prompts), 4)
        self.assertEqual(git(self.remote, "rev-parse", "main"), base)

    def test_raw_bytes_diagnostic_points_at_shared_response_helper(self):
        self.plan()
        source = ("def problem():\n    return '400 Bad Request', [], 'ok'.encode()\n"
                  "def app(environ, start_response):\n    status, fields, body = problem()\n"
                  "    start_response(status, fields)\n    return body\n"
                  "print(b''.join(app({}, lambda *args: None)).decode())\n")
        worker = Worker(self.root, [create("tools/say.py", source), replace("'ok'.encode()", "['ok'.encode()]")])
        work, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertIn("Iterating a single bytes object yields integers", worker.prompts[1])
        self.assertIn("tools/say.py:2 returns a tuple with raw bytes", worker.prompts[1])
        self.assertNotIn("bytes-like", (work / "report.md").read_text())

    def test_publication_refuses_inconsistent_receipts_and_substituted_commit(self):
        base = self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        work, row = implement(self.checkout, "main", None, False, lambda: worker)
        self.assertEqual(row["state"], "VERIFIED")
        git(self.checkout, "commit", "--allow-empty", "-m", "Different child of the pinned base")
        replacement = git(self.checkout, "rev-parse", "HEAD")
        git(self.checkout, "push", str(work.parent / "objects.git"), "HEAD:refs/heads/other")
        for changed, error in (({"final_checks": {}}, "incomplete milestone"),
                               ({"commit": replacement}, "candidate reference")):
            with sqlite3.connect(work / "record.sqlite3") as db:
                db.execute("UPDATE trial SET data=? WHERE id=1", (json.dumps(row | changed),))
            with self.assertRaisesRegex(ValueError, error):
                implement(self.checkout, "main", None, True, self.unexpected_worker)
            self.assertEqual(git(self.remote, "rev-parse", "main"), base)

    def test_saved_plan_cannot_bypass_targeted_review_on_a_later_launch(self):
        base = self.plan(review="targeted")
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        work, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(row["state"], "IN_REVIEW")
        plan = work / "base/.hybrid/plan.json"
        plan.write_text(plan.read_text().replace("targeted", "mechanical"))
        with self.assertRaisesRegex(ValueError, "Saved snapshot changed"):
            implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual(git(self.remote, "rev-parse", "main"), base)

    def test_legacy_fenced_reply_recovers_with_no_calls_and_no_lost_predecessor(self):
        self.plan(predecessor=True)
        legacy = [create("first.py", "print('ok')\n"), create("tools/say.py", "print('no')\n"),
                  replace("no", "almost"), replace("almost", "ok")]
        for reply in legacy:
            del reply["documentation"]
        worker = Worker(self.root, [*legacy[:-1], fenced(legacy[-1])])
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
        self.assertIn("Earlier run", git(self.remote, "show", f"main:{result['notes']}"))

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

    def test_upgrade_after_repair_round_expires_before_a_new_call(self):
        self.plan(predecessor=True)
        worker = Worker(self.root, [create("first.py", "print('ok')\n"), create("tools/say.py", "print('one')\n"),
                                    replace("one", "two"), replace("two", "three"), replace("three", "ok")])
        work, initial = implement(self.checkout, "main", None, True, lambda: worker)
        with patch("hybrid_coder.m2.time") as clock:
            clock.time.return_value = time.time() + 900
            _, expired = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual(expired["outcome"], "trial_timeout")
        self.assertEqual(expired["attempts"], initial["attempts"])
        self.assertEqual(expired["recoveries"][-1]["first_attempt"], 5)
        self.assertIn("fresh time budget", (work / "report.md").read_text())
        self.assertFalse((work / "attempt-05").exists())
        self.assertEqual(implement(self.checkout, "main", None, True, self.unexpected_worker,
                                   retry_blocked=False)[1], expired)

        expired["binding"]["controller"]["m2.py"] = "previous"
        digest = sha(json.dumps(expired["binding"]["controller"], sort_keys=True).encode())
        with sqlite3.connect(work / "record.sqlite3") as db:
            db.execute("UPDATE trial SET data=? WHERE id=1", (json.dumps(expired),))
        with self.assertRaisesRegex(ValueError, "controller changed"):
            implement(self.checkout, "main", None, True, self.unexpected_worker)
        with patch("hybrid_coder.plan_recovery.INTERFACE_CONTROLLER", digest):
            _, resumed = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(resumed["state"], "PUBLISHED")
        self.assertEqual(resumed["attempts"][:4], expired["attempts"])
        self.assertEqual(len(worker.prompts), 5)
        self.assertIn("print('three')", worker.prompts[-1])
        self.assertIn("task/result", worker.prompts[-1])
        self.assertEqual(resumed["publication"]["attempts"], 1)
        self.assertEqual(implement(self.checkout, "main", None, True, self.unexpected_worker)[1], resumed)

    def test_deadline_during_discovery_before_first_call(self):
        self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        with patch("hybrid_coder.m2.time") as clock:
            clock.time.side_effect = [1000, 1001, 1600]
            work, expired = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual((expired["outcome"], expired["attempts"]), ("trial_timeout", []))
        self.assertIn("say · Time budget expired", (work / "report.md").read_text())
        _, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual((row["state"], len(worker.prompts)), ("PUBLISHED", 1))

    def test_expiry_before_next_task_does_not_reopen_the_verified_predecessor(self):
        self.plan(predecessor=True)
        worker = Worker(self.root, [create("first.py", "print('ok')\n"), create("tools/say.py", "print('ok')\n")])
        with patch("hybrid_coder.m2.time") as clock:
            clock.time.return_value = time.time()

            def prepare(plan, task, source, feedback):
                if task.id == "say":
                    clock.time.return_value += 900
                return prompt_for(plan, task, source, feedback)

            with patch("hybrid_coder.implement.prompt_for", side_effect=prepare):
                work, blocked = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(blocked["outcome"], "trial_timeout")
        self.assertEqual(blocked["tasks_done"], ["first"])
        self.assertIn("ERROR: say · Time budget expired", (work / "report.md").read_text())
        _, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(row["recoveries"][-1]["task"], "say")
        self.assertEqual((row["state"], row["submissions"]), ("PUBLISHED", 2))

    def test_case_cut_short_by_round_deadline_can_resume_without_another_call(self):
        self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        with patch("hybrid_coder.plan.time") as clock, patch("hybrid_coder.m2.time") as tasks:
            tasks.time.return_value = 1000
            clock.time.return_value = 1599
            with patch("hybrid_coder.plan.run_isolated", return_value=(None, b"", "timeout")) as check:
                _, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(check.call_args.args[3], 1)
        self.assertEqual(row["outcome"], "check_deadline")
        _, resumed = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual((resumed["state"], resumed["submissions"]), ("PUBLISHED", 1))

    def test_expired_check_clock_resumes_next_case_and_keeps_final_commit(self):
        self.plan()
        path = self.checkout / ".hybrid/checks/task.json"
        fixture = json.loads(path.read_bytes())
        fixture["cases"].append({**fixture["cases"][0], "id": "second", "args": ["second"]})
        path.write_text(json.dumps(fixture))
        git(self.checkout, "commit", "-am", "Add a second case")
        git(self.checkout, "push", "origin", "main")
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        now = time.time()
        with patch("hybrid_coder.plan.time") as clock, patch("hybrid_coder.plan.run_isolated", wraps=run_isolated) as check:
            clock.time.side_effect = [now, now + 900]
            work, row = implement(self.checkout, "main", None, True, lambda: worker)
            self.assertEqual(row["outcome"], "check_deadline")
            self.assertEqual(row["attempts"][0]["checks"]["task"]["ran"], 1)
            self.assertEqual(check.call_count, 1)
            clock.time.side_effect = [now, now, now, now + 900]
            _, partial = implement(self.checkout, "main", None, True, self.unexpected_worker)
            self.assertEqual(partial["outcome"], "check_deadline")
            self.assertEqual(partial["tasks_done"], ["say"])
            self.assertEqual(partial["final_checks"]["task"]["ran"], 2)
            self.assertNotIn("publication", partial)
            self.assertEqual(check.call_args_list[1].args[2], ["tools/say.py", "second"])
            clock.time.side_effect = [now]
            with patch("hybrid_coder.implement.commit_candidate", side_effect=AssertionError("Repeated commit")):
                _, result = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual(check.call_count, 5)
        self.assertEqual(result["commit"], partial["commit"])
        self.assertEqual((result["state"], result["publication"]["attempts"]), ("PUBLISHED", 1))
        self.assertEqual(read_record(work), result)

    def test_individual_case_timeout_is_not_a_round_deadline(self):
        self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('ok')\n")])
        with patch("hybrid_coder.plan.run_isolated", return_value=(None, b"", "timeout")):
            _, blocked = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(blocked["outcome"], "check_timeout")
        self.assertEqual(implement(self.checkout, "main", None, True, self.unexpected_worker)[1], blocked)

    def test_expired_interruption_reconciles_reply_and_preserves_spent_calls(self):
        self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('bad')\n"), replace("bad", "worse"),
                                    replace("worse", "still wrong")])
        generate = worker.generate

        def pause(*args):
            generate(*args)
            if len(worker.prompts) == 2:
                raise KeyboardInterrupt

        with patch.object(worker, "generate", pause), self.assertRaises(KeyboardInterrupt):
            implement(self.checkout, "main", None, True, lambda: worker)
        with patch("hybrid_coder.m2.time.time", return_value=time.time() + 900):
            _, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual((row["outcome"], row["submissions"]), ("failed", 3))
        self.assertEqual(row["recoveries"][-1]["first_attempt"], 1)
        self.assertTrue(row["recoveries"][-1]["clock_only"])
        self.assertEqual(len(worker.prompts), 3)
        self.assertIn("print('worse')", worker.prompts[-1])

    def test_expired_interruption_without_a_reply_stays_uncertain(self):
        self.plan()
        worker = Worker(self.root, [])
        with patch.object(worker, "generate", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            implement(self.checkout, "main", None, True, lambda: worker)
        with patch("hybrid_coder.m2.time.time", return_value=time.time() + 900):
            _, row = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual((row["outcome"], row["submissions"]), ("request_uncertain", 1))
        self.assertEqual(implement(self.checkout, "main", None, True, self.unexpected_worker)[1], row)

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

    def test_repeated_interface_failure_survives_upgrade_and_guides_next_repair(self):
        self.plan(predecessor=True)
        (self.checkout / "tools").mkdir()
        (self.checkout / "tools/probe.py").write_text(
            "import sys\nfrom say import app\n"
            "calls = []\n"
            "def private_callback(status, fields): calls.append(status)\n"
            "if sys.argv[1] != 'import':\n"
            "    body = b''.join(app({'PATH_INFO': sys.argv[1]}, private_callback))\n"
            "    assert calls == ['200 OK'] and body == sys.argv[1].encode()\n"
            "print('ok')\n")
        spec = {"entrypoint": "tools/probe.py", "cases": [
            {"id": name, "args": [name], "stdin": "", "stdout": "ok\n", "stderr": "", "exit": 0}
            for name in ("item", "price", "menu", "sale", "import")]}
        for group in ("task", "release"):
            (self.checkout / f".hybrid/checks/{group}.json").write_text(json.dumps(spec))
        git(self.checkout, "add", ".")
        git(self.checkout, "commit", "-m", "Check the WSGI interface")
        git(self.checkout, "push", "origin", "main")
        broken = ("def app(environ, start_response):\n"
                  "    data = environ['PATH_INFO'].encode()\n"
                  "    return '200 OK', [], [data]\n")
        worker = Worker(self.root, [create("first.py", "print('ok')\n"), create("tools/say.py", broken),
                                    replace(".encode()", ".encode('utf-8')"),
                                    replace("[data]", "[bytes(data)]")])
        work, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(row["tasks_done"], ["first"])
        report = (work / "report.md").read_text()
        self.assertIn("4 cases share the first failure", report)
        self.assertIn("Same first failure on 3 consecutive checked candidates", report)
        self.assertNotIn("bytes-like", report)
        self.assertNotIn("start_response", report)
        self.assertNotIn("publication", row)
        self.assertIn("never reads start_response", worker.prompts[2])

        row["binding"]["controller"]["plan.py"] = "old"
        digest = sha(json.dumps(row["binding"]["controller"], sort_keys=True).encode())
        with sqlite3.connect(work / "record.sqlite3") as db:
            db.execute("UPDATE trial SET data=? WHERE id=1", (json.dumps(row),))
        repair = Worker(self.root, [None, replace("return '200 OK', [], [bytes(data)]",
                                                "start_response('200 OK', [])\n    return [data]")])
        with patch("hybrid_coder.plan_recovery.DIRECT_JSON_CONTROLLER", digest):
            _, resumed = implement(self.checkout, "main", None, True, lambda: repair)
        self.assertEqual(resumed["state"], "PUBLISHED")
        self.assertEqual(resumed["attempts"][:4], row["attempts"])
        self.assertNotIn("diagnostic_checks", resumed["recoveries"][-1])
        self.assertEqual(len(repair.prompts), 2)
        for prompt in repair.prompts:
            self.assertIn("Same first failure on 3", prompt)
            self.assertIn("4 cases share", prompt)
            self.assertIn("1/5 cases passed. Implementation attempts left in this round: 3", prompt)
            self.assertIn("TypeError: sequence item 0", prompt)
            self.assertIn("call start_response(status, headers)", prompt)
            self.assertIn("iterable of bytes", prompt)
            self.assertNotIn("private_callback", prompt)
        self.assertEqual(resumed["final_checks"]["release"]["passed"], 5)
        self.assertEqual(resumed["publication"]["attempts"], 1)
        self.assertEqual(implement(self.checkout, "main", None, True, self.unexpected_worker)[1], resumed)

    def test_task_frame_and_unused_parameter_are_optional_and_keep_prompt_within_limit(self):
        self.plan()
        worker = Worker(self.root, [create("tools/say.py", "def convert(text, emit):\n"
                                         "    return text + 1\nconvert('x', print)\n"),
                                    replace("return text + 1", "emit('ok')")])
        work, row = implement(self.checkout, "main", None, True, lambda: worker)
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertIn("tools/say.py:2  return text + 1", worker.prompts[1])
        self.assertIn("convert never reads emit", worker.prompts[1])
        self.assertNotIn("return text", (work / "report.md").read_text())
        plan = load_plan(work / "base")
        feedback = row["attempts"][0]["feedback"]
        source = work / "attempt-01/candidate"
        with patch("hybrid_coder.plan.run_isolated", return_value=(None, b"", "timeout")):
            partial = prompt_for(plan, plan.tasks[0], source, feedback)
        self.assertIn("TypeError", partial)
        self.assertNotIn("never reads", partial)
        with patch("hybrid_coder.plan.MAX_PROMPT_BYTES", len(partial.encode())):
            self.assertEqual(prompt_for(plan, plan.tasks[0], source, feedback), partial)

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

    def test_known_upgrade_reuses_pre_notes_reply_without_renewing_active_budget(self):
        self.plan()
        reply = create("tools/say.py", "print('ok')\n")
        del reply["documentation"]
        worker = Worker(self.root, [reply])
        generate = worker.generate

        def pause(*args):
            generate(*args)
            raise KeyboardInterrupt

        with patch.object(worker, "generate", pause), self.assertRaises(KeyboardInterrupt):
            implement(self.checkout, "main", None, True, lambda: worker)
        work = next((self.root / "state").glob("hybrid-coder/implement/*/say"))
        saved = read_record(work)
        old = saved["binding"]
        old["response_sha256"] = PRE_NOTES_GUIDE
        old["controller"]["plan.py"] = "older"
        digest = sha(json.dumps(old["controller"], sort_keys=True).encode())
        with sqlite3.connect(work / "record.sqlite3") as db:
            db.execute("UPDATE trial SET data=? WHERE id=1", (json.dumps(saved),))
        with patch("hybrid_coder.plan_recovery.DEADLINE_CONTROLLER", digest):
            _, result = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual(result["upgrades"], [old])
        self.assertFalse(result.get("recoveries"))
        self.assertEqual(result["attempts"][0]["started_at"], saved["attempts"][0]["started_at"])
        self.assertEqual((result["state"], result["submissions"]), ("PUBLISHED", 1))
        self.assertIn("Earlier run", (work / "verified" / result["notes"]).read_text())

    def test_verified_pr1_upgrade_publishes_without_rechecking_or_inference(self):
        from hybrid_coder.plan_recovery import PR1_GUIDE
        self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print('ok')")])
        work, saved = implement(self.checkout, "main", None, False, lambda: worker)
        self.assertEqual(saved["state"], "VERIFIED")
        old = saved["binding"]
        old["controller"]["plan.py"] = "previous-release"
        old["response_sha256"] = PR1_GUIDE
        digest = sha(json.dumps(old["controller"], sort_keys=True).encode())
        with sqlite3.connect(work / "record.sqlite3") as db:
            db.execute("UPDATE trial SET data=? WHERE id=1", (json.dumps(saved),))
        with patch("hybrid_coder.plan_recovery.ANCHOR_CONTROLLER", digest), \
                patch("hybrid_coder.plan.run_isolated", side_effect=AssertionError):
            _, result = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual(result["commit"], saved["commit"])
        self.assertEqual(result["upgrades"], [old])
        self.assertEqual(result["state"], "PUBLISHED")
        self.assertEqual(implement(self.checkout, "main", None, True, self.unexpected_worker)[1], result)

    def test_handoff_upgrade_keeps_interrupted_final_commit(self):
        self.plan()
        worker = Worker(self.root, [create("tools/say.py", "print( 'ok' )")])
        with patch("hybrid_coder.plan.run_isolated", side_effect=[(0, b"ok\n", ""), KeyboardInterrupt]), \
                self.assertRaises(KeyboardInterrupt):
            implement(self.checkout, "main", None, True, lambda: worker)
        work = next((self.root / "state").glob("hybrid-coder/implement/*/say"))
        saved = read_record(work)
        source_digest = saved.pop("release_source_sha256")
        saved["binding"]["controller"]["plan.py"] = "previous-handoff"
        digest = sha(json.dumps(saved["binding"]["controller"], sort_keys=True).encode())
        with sqlite3.connect(work / "record.sqlite3") as db:
            db.execute("UPDATE trial SET data=? WHERE id=1", (json.dumps(saved),))
        with patch("hybrid_coder.plan_recovery.HANDOFF_CONTROLLER", digest):
            _, result = implement(self.checkout, "main", None, True, self.unexpected_worker)
        self.assertEqual(result["commit"], saved["commit"])
        self.assertEqual(result["release_source_sha256"], source_digest)
        self.assertEqual(result["final_started_at"], saved["final_started_at"])
        self.assertEqual(result["publication"]["attempts"], 1)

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
