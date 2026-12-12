from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from hybrid_coder.brief import (
    BRIEF,
    DEFAULTS,
    allowed,
    encode,
    load_inputs,
    parse_brief,
    profile_path,
)
from hybrid_coder.brief_run import BriefRun, Halt
from hybrid_coder.live_worker import save_receipt
from hybrid_coder.planner import Index, compile_plan, plan_feature
from hybrid_coder.project001 import ROOT

from hybrid_coder.brief import create_profile
from hybrid_coder.implement import implement, read_record
from hybrid_coder.plan_git import git
from hybrid_coder.brief_tests import compile_cases


SAMPLE = ROOT / "examples/brief-milestone"
BODY = (SAMPLE / BRIEF).read_bytes()
TASK = dict(
    id="parse",
    objective="Implement duration CLI",
    depends_on=[],
    context=[],
    write_paths=["duration.py", "total_duration.py"],
    covers=["A1", "A2", "A3"],
    interfaces=["duration.py CLI"],
    test_ideas=["leading zeroes"],
)
PLAN = dict(kind="plan", tasks=[TASK])


class Worker:
    def __init__(self, replies):
        self.identity = {"origin_digest": "brief-fixture", "model": "fixture"}
        self.replies = iter(replies)
        self.prompts = []

    def generate(self, prompt, seed, output, timeout, lease, **options):
        self.prompts.append(prompt)
        reply = next(self.replies)
        if isinstance(reply, Exception):
            raise reply
        body = {"choices": [{"message": {"content": json.dumps(reply)}}]}
        save_receipt(output, dict(status="received", body=json.dumps(body)))


class Project(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                XDG_CONFIG_HOME=str(self.root / "cfg"),
                XDG_STATE_HOME=str(self.root / "state"),
            )
        )
        self.base = self.root / "base"
        (self.base / ".hybrid").mkdir(parents=True)
        (self.base / BRIEF).write_bytes(BODY)
        self.key = "123"
        path = profile_path(self.key)
        path.parent.mkdir(parents=True)
        path.write_bytes(encode(dict(DEFAULTS, identity=self.key)))
        self.feature = load_inputs(self.base, self.key, "main")
        self.index = Index(self.base, self.feature.policy)


class Planning(Project):
    def test_grammar_and_examples(self):
        self.assertEqual(parse_brief(BODY), parse_brief(BODY.replace(b"\n", b"\r\n")))
        for data in (
            BODY + b"\n## Other\n",
            BODY + b"\n## Goal\n",
            BODY.replace(b"A2", b"A1"),
            BODY.replace(b"Baseline:", b"#"),
        ):
            with self.assertRaisesRegex(ValueError, "line"):
                parse_brief(data)
        raw = BODY + b'\n## Examples\n["A1","duration.py",["2:00"],0,"120\\n",""]\n'
        (self.base / BRIEF).write_bytes(raw)
        path = profile_path(self.key)
        path.write_bytes(encode(dict(DEFAULTS, identity=self.key, examples=True)))
        feature = load_inputs(self.base, self.key, "main")
        self.assertEqual(feature.gaps, ["A2", "A3"])
        self.assertEqual(feature.checks["example-1"]["cases"][0]["stdout"], "120\n")

    def test_v1_and_conflict(self):
        shutil.copytree(ROOT / "examples/python-milestone", self.base, dirs_exist_ok=True)
        (self.base / BRIEF).unlink()
        old = load_inputs(self.base, self.key, "main")
        (self.base / BRIEF).write_bytes(BODY)
        with self.assertRaisesRegex(ValueError, "Baseline"):
            load_inputs(self.base, self.key, "main")
        for path in old.write_paths:
            (self.base / path).touch()
        (self.base / BRIEF).write_bytes(BODY.replace(b"none", old.milestone.encode()))
        feature = load_inputs(self.base, self.key, "main")
        self.assertEqual(len(feature.checks), len(old.checks))
        self.assertEqual(feature.gaps, ["A1", "A2", "A3"])

    def test_scope_and_explore(self):
        (self.base / "helper.py").write_text("def fn(): pass\nfn()\n")
        (self.base / "secrets.py").write_text("do not disclose")
        index = Index(self.base, self.feature.policy)
        self.assertNotIn("disclose", index.overview())
        for p in ("tests.py", "test_feature.py", "secrets.py", "deploy.py", "tools/abc.py"):
            self.assertFalse(allowed(self.feature.policy, p))

        def explore(**op):
            return index.explore(dict(kind="explore", operations=[op]))

        for op in ("definitions", "references", "search"):
            self.assertIn("helper.py:1", explore(op=op, query="fn"))
        with self.assertRaises(ValueError):
            explore(op="read", path="secrets.py", start=1, end=1)
        with self.assertRaises(ValueError):
            explore(op="shell", query="whoami")

    def test_authority_and_dependency_rejections(self):
        for change in (
            dict(covers=["A1"]),
            dict(checks=[]),
            dict(review="mechanical"),
            dict(shell="echo"),
            dict(context=["missing.py"]),
            dict(depends_on=["parse"]),
            dict(depends_on=["x"]),
            dict(write_paths=[".hybrid/plan.json"]),
            dict(context=["../app.py"]),
            dict(write_paths=["test.py"]),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                compile_plan(self.feature, self.index, dict(PLAN, tasks=[dict(TASK, **change)]))
        with self.assertRaises(ValueError):
            compile_plan(self.feature, self.index, dict(PLAN, tasks=[TASK, dict(TASK, id="b")]))

    def planning(self, worker):
        db = self.enterContext(closing(sqlite3.connect(self.root / "trial.db")))
        run = BriefRun(db, dict(budget=dict(calls=32, seconds=1800)), self.root)
        run.worker = lambda: worker
        run.lease = None
        return plan_feature(run, self.feature, self.index)

    def test_redundant_create_context_and_public_http_contract(self):
        task = dict(
            TASK,
            write_paths=["server.py"],
            context=["server.py"],
            interfaces=["GET /items, POST /items"],
        )
        plan = compile_plan(self.feature, self.index, dict(PLAN, tasks=[task]))
        self.assertEqual(plan.tasks[0].context, ())
        with self.assertRaisesRegex(ValueError, "Unordered write"):
            compile_plan(self.feature, self.index, dict(PLAN, tasks=[task, dict(task, id="more")]))
        with self.assertRaisesRegex(ValueError, "approved write"):
            compile_plan(self.feature, self.index, dict(PLAN, tasks=[dict(task, write_paths=[])]))

    def test_repair_replay(self):
        worker = Worker([{}, PLAN])
        self.assertEqual(self.planning(worker), self.planning(worker))
        self.assertEqual(len(worker.prompts), 2)
        self.assertEqual(
            json.loads((self.root / "plan.json").read_bytes())["acceptance"],
            self.feature.acceptance,
        )

    def test_exhaustion(self):
        worker = Worker([{}, {}])
        with self.assertRaises(Halt):
            self.planning(worker)
        self.assertEqual(len(worker.prompts), 2)
        self.assertFalse((self.root / "plan.json").exists())


SMALL = b"""# hello

Baseline: none
## Goal
A greeting
## Constraints
Python CLI
## Acceptance
- A1 hello.py prints hi
## Out of scope
Other languages
"""
PROPOSAL = dict(
    kind="plan",
    tasks=[dict(TASK, write_paths=["hello.py"], covers=["A1"], interfaces=["hello.py CLI"])],
)
TEST = dict(
    kind="tests",
    cases=[dict(entrypoint="hello.py", args=[], stdin="", stdout="hi\n", stderr="", exit=0)],
)
REVIEW = dict(kind="review", findings=[])
GOOD = dict(
    kind="edit",
    documentation="Running hello.py prints hi.",
    edits=[dict(op="create", path="hello.py", content="print('hi')\n")],
)
PACK = dict(
    fixture=dict(
        entrypoint="hello.py",
        cases=[dict(id="expected", args=[], stdin="", stdout="hi\n", stderr="", exit=0)],
    ),
    covers=["A1"],
)


class Workflow(Project):
    def setup_run(self, replies, checks=None, body=SMALL, **policy):
        (self.base / BRIEF).write_bytes(body)
        self.remote = self.root / "remote.git"
        git(self.root, "init", "--bare", "--initial-branch=main", str(self.remote))
        git(self.base, "init", "--initial-branch=main")
        git(self.base, "remote", "add", "origin", str(self.remote))
        git(self.base, "add", BRIEF)
        git(
            self.base,
            "-c",
            "user.name=Tester",
            "-c",
            "user.email=test@localhost",
            "commit",
            "-m",
            "brief",
        )
        git(self.base, "push", "origin", "main")
        self.profile = create_profile(
            self.base,
            "main",
            review="mechanical",
            checks=[PACK] if checks is None else checks,
            **policy,
        )
        self.worker = Worker(replies)

    def launch(self, push=True):
        return implement(self.base, "main", None, push, lambda: self.worker)

    def test_review_for_uncovered_and_risk(self):
        self.setup_run([PROPOSAL, TEST, GOOD, REVIEW], checks=[])
        root, row = self.launch()
        self.assertEqual(row["state"], "IN_REVIEW")
        self.assertEqual(row["gaps"], ["A1"])
        self.assertNotIn("publication", row)
        self.assertTrue((root / "worker-tests.json").is_file())
        (root / "worker-tests.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "Changed pinned"):
            self.launch()

    def test_migration(self):
        self.setup_run(
            [PROPOSAL, TEST, GOOD, REVIEW], body=SMALL.replace(b"greeting", b"database migration")
        )
        self.assertEqual(self.launch()[1]["state"], "IN_REVIEW")

    def test_success_with_repair_and_replay(self):
        bad = dict(GOOD, edits=[dict(GOOD["edits"][0], content="print('bye')\n")])
        fix = dict(GOOD, edits=[dict(path="hello.py", before="'bye'", after="'hi'")])
        self.setup_run([PROPOSAL, TEST, bad, fix, REVIEW])
        root, row = self.launch()
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertIn("bye", self.worker.prompts[-2])
        self.assertEqual(self.launch()[1], row)
        self.assertEqual(row["publication"]["attempts"], 1)
        self.assertEqual(len(self.worker.prompts), 5)
        self.assertEqual(read_record(root)["submissions"], 5)

    def test_uncertain(self):
        self.setup_run([RuntimeError("interrupted")])
        with self.assertRaises(RuntimeError):
            self.launch()
        root, row = self.launch()
        self.assertEqual(row["outcome"], "request_uncertain")
        self.assertEqual(len(self.worker.prompts), 1)

    def test_interruption_at_each_stage(self):
        self.setup_run([PROPOSAL, TEST, GOOD, REVIEW])
        generate = self.worker.generate

        def interrupt(*args, **kwargs):
            generate(*args, **kwargs)
            raise KeyboardInterrupt

        self.worker.generate = interrupt
        for _ in range(4):
            with self.assertRaises(KeyboardInterrupt):
                self.launch()
        self.assertEqual(self.launch()[1]["state"], "PUBLISHED")
        self.assertEqual(len(self.worker.prompts), 4)

    def test_failed_independent_check(self):
        wrong = dict(
            PACK,
            fixture=dict(
                PACK["fixture"], cases=[dict(PACK["fixture"]["cases"][0], stdout="other")]
            ),
        )
        self.setup_run([PROPOSAL, TEST, GOOD, REVIEW], checks=[wrong])
        root, row = self.launch()
        self.assertEqual(row["outcome"], "final_checks")
        self.assertNotIn("publication", row)
        self.assertNotIn("expected", json.dumps(row["calls"]))

    def test_scope_and_test_provenance(self):
        plan = compile_plan(self.feature, self.index, PLAN)
        for item in (
            dict(program="assert True"),
            dict(program="import nonexistent\nassert nonexistent.x"),
            dict(TEST["cases"][0], origin="independent"),
        ):
            with self.assertRaises(ValueError):
                compile_cases(dict(TEST, cases=[item]), plan.tasks[0], self.index, plan)

    def test_budget_persists(self):
        self.setup_run([PROPOSAL, TEST], calls=2)
        _, row = self.launch()
        self.assertEqual(row["outcome"], "budget")
        self.assertEqual(self.launch()[1]["submissions"], 1)

    def test_final_interruption_and_lost_ack(self):
        from hybrid_coder.sandbox import run_isolated
        from hybrid_coder.plan_git import publish_commit

        self.setup_run([PROPOSAL, TEST, GOOD, REVIEW])
        checks = []

        def interrupt(target, *args, **kwargs):
            checks.append(target.name)
            if target.name == "verified":
                raise KeyboardInterrupt
            return run_isolated(target, *args, **kwargs)

        with (
            patch("hybrid_coder.plan.run_isolated", side_effect=interrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.launch()

        def lose_ack(*args):
            publish_commit(*args)
            raise KeyboardInterrupt

        with (
            patch("hybrid_coder.plan_git.publish_commit", side_effect=lose_ack),
            patch("hybrid_coder.implement.publish_commit", side_effect=lose_ack),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.launch()
        _, row = self.launch()
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertEqual(row["publication"]["attempts"], 1)
        self.assertEqual(len(self.worker.prompts), 4)

    def test_stale_policy_and_remote(self):
        self.setup_run([PROPOSAL, TEST, GOOD, REVIEW])
        root, row = self.launch(False)
        original = self.profile.read_bytes()
        self.profile.write_bytes(encode(dict(json.loads(original), create=False)))
        with self.assertRaises(ValueError):
            self.launch()
        self.profile.write_bytes(original)
        git(
            self.base,
            "-c",
            "user.name=Tester",
            "-c",
            "user.email=test@localhost",
            "commit",
            "--allow-empty",
            "-m",
            "advance",
        )
        git(self.base, "push", "origin", "main")
        self.assertEqual(self.launch()[1]["state"], "REMOTE_MOVED")
        self.assertTrue((root / "candidate.diff").is_file())

    def test_review_correction(self):
        issue = dict(criterion="A1", file="hello.py", impact="Make behavior note clearer.")
        fix = dict(GOOD, edits=[dict(path="hello.py", before="print('hi')", after='print("hi")')])
        self.setup_run([PROPOSAL, TEST, GOOD, dict(REVIEW, findings=[issue]), fix, REVIEW])
        root, row = self.launch()
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertEqual(row["tasks_done"], ["parse", "review-correction"])
        self.assertEqual(self.launch()[1], row)

    def test_ambiguous_decision(self):
        self.setup_run([dict(kind="blocked", reason="A1 conflicts", question="What should print?")])
        root, row = self.launch()
        self.assertEqual(row["state"], "BLOCKED")
        self.assertIn("What should print?", (root / "report.md").read_text())
        self.assertEqual(len(self.worker.prompts), 1)

    def test_profile_missing_or_discovery_denied_before_reservation(self):
        from hybrid_coder.live_worker import WorkerError

        self.setup_run([])
        with patch(
            "hybrid_coder.implement.ready_worker",
            return_value=lambda: (_ for _ in ()).throw(WorkerError("Denied")),
        ):
            root, row = self.launch()
        self.assertEqual(row["state"], "ENVIRONMENT_BLOCKED")
        self.assertEqual(row["submissions"], 0)
        self.profile.unlink()
        with self.assertRaisesRegex(ValueError, "profile --branch main"):
            self.launch()

    def test_recheck_does_not_repeat_freeze_or_edit(self):
        self.setup_run([PROPOSAL, TEST, GOOD, REVIEW])
        original = BriefRun.pin

        def interrupt(run, path, content):
            original(run, path, content)
            if path == "worker-tests.json":
                raise KeyboardInterrupt

        with patch.object(BriefRun, "pin", interrupt), self.assertRaises(KeyboardInterrupt):
            self.launch()
        self.assertEqual(len(self.worker.prompts), 2)
        root, row = self.launch()
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertEqual(len(self.worker.prompts), 4)
        self.assertNotIn("pack-1", self.worker.prompts[0])
        self.assertNotIn('"id": "expected"', str(self.worker.prompts))
        with self.assertRaisesRegex(ValueError, "Changed saved"):
            (root / "call-01/reply.json").write_text("{}")
            self.launch()

    def test_registered_pack_cannot_be_missing(self):
        self.setup_run(
            [],
            regressions=[dict(path=str(self.root / "gone.json"), sha256="0" * 64, parent="a" * 40)],
        )
        with self.assertRaisesRegex(ValueError, "Missing or changed required"):
            self.launch()
        self.assertFalse(self.worker.prompts)

    def test_local_profile_disallows_alias_and_implicit_creates(self):
        original = self.feature.policy
        self.assertFalse(allowed(original, ".env.py"))
        for path in ("dir/../a.py", "./a.py", "/tmp/x.py", "module\\other.py"):
            with self.assertRaises(ValueError):
                allowed(original, path)
        original["create"] = False
        with self.assertRaisesRegex(ValueError, "Cannot create"):
            compile_plan(self.feature, self.index, PLAN)

    def test_existing_public_symbol_matches_approved_module(self):
        (self.base / "worker.py").write_text("def calculate(x): return x\n")
        index = Index(self.base, self.feature.policy)
        task = dict(TASK, write_paths=["worker.py"], interfaces=["worker.calculate(x)"])
        self.assertEqual(
            compile_plan(self.feature, index, dict(PLAN, tasks=[task])).write_paths, ["worker.py"]
        )
        with self.assertRaisesRegex(ValueError, "public interface"):
            compile_plan(
                self.feature,
                index,
                dict(PLAN, tasks=[dict(task, interfaces=["unrelated.hidden()"])]),
            )

    def test_optional_effort_is_explicit(self):
        from hybrid_coder.plan_status import manual_effort

        f = self.root / "measurements.json"
        groups = {
            key: dict(frontier_output_tokens=12, operator_seconds=None)
            for key in ("preparation", "review", "corrections", "abandoned")
        }
        f.write_bytes(encode(groups))
        self.assertIn("frontier_output_tokens 48", manual_effort(f))
        self.assertIn("operator_seconds unknown", manual_effort(f))
        groups["review"]["operator_seconds"] = -1
        f.write_bytes(encode(groups))
        with self.assertRaises(ValueError):
            manual_effort(f)

    def test_example_can_publish_only_with_explicit_approval(self):
        self.setup_run(
            [PROPOSAL, TEST, GOOD, REVIEW],
            checks=[],
            body=SMALL + b'\n## Examples\n["A1","hello.py",[],0,"hi\\n",""]\n',
            examples=True,
        )
        root, row = self.launch()
        self.assertEqual(row["state"], "PUBLISHED")
        self.assertEqual(row["final_checks"]["example-1"]["passed"], 1)
        self.assertNotIn(
            "worker-tests.json",
            json.dumps(git(self.remote, "ls-tree", "-r", "--name-only", "main").decode()),
        )
        log = (self.base / ".hybrid/diagnostics.jsonl").read_text()
        self.assertIn("skill_sha256", log)
        self.assertNotIn("print('hi')", log)
        self.assertIn("calls and", (self.base / ".hybrid/state.md").read_text())

    def test_frozen_pack_later_is_only_a_regression(self):
        from hybrid_coder.project001 import sha

        self.setup_run([PROPOSAL, TEST, GOOD, REVIEW])
        root, row = self.launch()
        file = root / "worker-tests.json"
        config = json.loads(self.profile.read_bytes())
        config.update(
            checks=[],
            regressions=[
                dict(path=str(file), sha256=sha(file.read_bytes()), parent=row["binding"]["base"])
            ],
        )
        self.profile.write_bytes(encode(config))
        feature = load_inputs(root / "verified", config["identity"], "main")
        self.assertEqual(feature.gaps, ["A1"])
        self.assertEqual(feature.checks["prior-0-worker-parse"]["origin"], "regression")

    def test_late_success_output_must_be_repaired_before_freeze(self):
        plan = compile_plan(self.feature, self.index, PLAN)
        case = "from duration import parse\nassert parse('0:00') == 0\nprint('PASS')"
        with self.assertRaisesRegex(ValueError, "success marker"):
            compile_cases(dict(TEST, cases=[dict(program=case)]), plan.tasks[0], self.index, plan)

    def test_new_brief_wins_over_old_targeted_run(self):
        self.setup_run(
            [
                PROPOSAL,
                TEST,
                GOOD,
                REVIEW,
                dict(kind="blocked", reason="Conflicting A1", question="Which?"),
            ],
            checks=[],
        )
        self.assertEqual(self.launch()[1]["state"], "IN_REVIEW")
        (self.base / BRIEF).write_bytes(SMALL.replace(b"# hello", b"# second"))
        git(
            self.base,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@localhost",
            "commit",
            "-am",
            "new brief",
        )
        git(self.base, "push", "origin", "main")
        root, row = self.launch()
        self.assertEqual(root.name, "second")
        self.assertEqual(row["outcome"], "worker_blocked")
        self.assertEqual(len(self.worker.prompts), 5)
