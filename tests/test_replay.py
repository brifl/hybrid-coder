"""Protocol tests use synthetic cases, no target checkout or live endpoint."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hybrid_coder.replay import score, replay
from hybrid_coder.workspace import snapshot, tree_hash


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app"
        self.app.mkdir()
        (self.app / ".hybrid").mkdir()
        self.pack = self.root / "pack"
        (self.pack / ".hybrid/checks").mkdir(parents=True)
        self.manifest = {
            "groups": [
                dict(
                    id="original",
                    group="regression",
                    fixture=".hybrid/checks/group.json",
                    entrypoint="verify.py",
                    cases=40,
                )
            ]
        }
        cases = [
            dict(id=f"c{i}", args=[], exit=0, stdout="ok\n", stdin="", stderr="") for i in range(40)
        ]
        (self.pack / ".hybrid/checks/group.json").write_text(
            json.dumps(dict(entrypoint="verify.py", cases=cases))
        )
        (self.pack / "verify.py").write_text("print('ok')\n")
        self.digest = tree_hash(snapshot(self.app))
        self.args = (self.root, "trial", self.app, self.digest, self.pack, self.manifest, True)

    def test_score_is_bound_and_not_repeated(self):
        with patch("hybrid_coder.replay.run_isolated", return_value=(0, b"ok\n", "")) as check:
            self.assertEqual(score(*self.args)["regression"], 40)
            self.assertEqual(score(*self.args)["regression"], 40)
            self.assertEqual(check.call_count, 40)
            (self.app / "changed.py").write_text("pass\n")
            with self.assertRaisesRegex(ValueError, "changed"):
                score(*self.args)

    def test_uncertain_verifier_never_passes(self):
        with patch("hybrid_coder.replay.run_isolated", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                score(*self.args)
            with self.assertRaisesRegex(ValueError, "interrupted"):
                score(*self.args)

    def test_failed_controls_prohibit_model_access(self):
        with (
            patch.dict("os.environ", {}),
            patch("hybrid_coder.replay.load_env"),
            patch("hybrid_coder.replay.arm") as arm,
        ):
            with self.assertRaises(ValueError):
                replay(self.app, self.root / "study")
            arm.assert_not_called()

    def test_both_frozen_before_scoring(self):
        root = self.root / "study"

        def arm(directory, label):
            target = directory / label / "frozen"
            target.mkdir(parents=True)
            return dict(
                final=True, model="fixture", controller="abc", sha256=tree_hash(snapshot(target))
            )

        seen = []

        def scorer(directory, label, *args):
            self.assertEqual(
                set(json.loads((directory / "both-frozen.json").read_bytes())), {"A", "B"}
            )
            seen.append(label)

        with (
            patch.dict("os.environ", {}),
            patch("hybrid_coder.replay.load_env"),
            patch("hybrid_coder.replay.controls"),
            patch("hybrid_coder.replay.arm", side_effect=arm),
            patch("hybrid_coder.replay.score", side_effect=scorer),
        ):
            replay(self.app, root)
            self.assertEqual(seen, ["A", "B"])
