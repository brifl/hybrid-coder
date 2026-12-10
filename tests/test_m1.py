import json
from pathlib import Path
import tempfile
import unittest

from hybrid_coder.checks import check_counts, run_check
from hybrid_coder.project001 import CHECKS, PROJECT, RUNNER, load_manifest, prompt_input
from hybrid_coder.workspace import apply_edits, decode_response, replace_spans, snapshot, tree_hash


def edit(before, after, path=RUNNER):
    return {"path": path, "before": before, "after": after}


class InputTests(unittest.TestCase):
    def test_conditions_differ_only_by_guidance(self):
        source = b"first\r\nsecond\n"
        shared = (PROJECT / "prompt.md").read_bytes().rstrip() + b"\n\n"
        guidance = (PROJECT / "guidance.md").read_bytes().rstrip() + b"\n\n"
        ordinary = prompt_input(source, "ordinary")
        self.assertIn(source, ordinary)
        self.assertEqual(prompt_input(source, "guided"), shared + guidance + ordinary[len(shared):])

    def test_manifest_cannot_expand_permissions_or_checks(self):
        original, _ = load_manifest(PROJECT / "task.json")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "task.json"
            for field, value in (("version", True), ("write_paths", [RUNNER, "tools/agentctl.py"]),
                                 ("limits", {**original["limits"], "automatic_frontier_requests": 1}),
                                 ("checks", []), ("target", {**original["target"], "base_commit": "HEAD"})):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    path.write_text(json.dumps({**original, field: value}), encoding="utf-8")
                    load_manifest(path)


class EditTests(unittest.TestCase):
    def test_normalized_spans_preserve_surrounding_bytes_and_use_local_endings(self):
        original = "préface\r\nalpha\r\nbeta\nunchanged\r\nomega".encode()
        edited = replace_spans(original, [edit("alpha\nbeta", "first\nsecond"), edit("omega", "fin")])
        self.assertEqual(edited, "préface\r\nfirst\r\nsecond\nunchanged\r\nfin".encode())

    def test_matches_must_be_unique_and_nonoverlapping(self):
        for edits in ([edit("", "new")], [edit("aa", "new")], [edit("aaa", "new"), edit("ab", "new")]):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                replace_spans(b"aaab", edits)

    def test_rejects_duplicate_json_keys_and_traversal(self):
        traversal = json.dumps({"kind": "edit", "edits": [edit("old", "new", "../" + RUNNER)]}).encode()
        for raw in (b'{"kind":"edit","kind":"blocked"}', traversal):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode_response(raw, [RUNNER])

    def test_invalid_later_anchor_does_not_publish_earlier_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, candidate = Path(tmp) / "base", Path(tmp) / "candidate"
            runner = base / RUNNER
            runner.parent.mkdir(parents=True)
            runner.write_bytes(b"original\r\n")
            entries = snapshot(base)
            with self.assertRaises(ValueError):
                apply_edits(base, entries, candidate, [edit("original", "changed"), edit("missing", "changed")])
            self.assertEqual(entries, snapshot(base))
            self.assertFalse(candidate.exists())


class CheckTests(unittest.TestCase):
    def test_candidate_failure_requires_complete_check_evidence(self):
        group = "vibe-001-contract"
        evidence = {"group": group, "ran": 10, "failed": 5, "invalid": 0}
        result = check_counts(group, 10, json.dumps(evidence), 1)
        self.assertEqual((result["status"], result["passed"]), ("failed", 5))
        for output, status in ((b"", 0), (json.dumps(evidence), 0), (json.dumps(evidence), 2),
                               (json.dumps({**evidence, "ran": 9}), 1),
                               (json.dumps({**evidence, "invalid": 1}), 1)):
            with self.subTest(output=output, status=status):
                self.assertEqual(check_counts(group, 10, output, status)["status"], "verifier_error")

    def test_timeout_is_distinct_from_candidate_failure(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as lease:
            source = Path(tmp) / "base"
            source.mkdir()
            verifier = Path(tmp) / "verifier.py"
            verifier.write_text("import time\ntime.sleep(10)\n", encoding="utf-8")
            check = "vibe-001-original"
            result = run_check(source, tree_hash(snapshot(source)), verifier, "candidate", check,
                               CHECKS[check][0], 0.1, lease.fileno())
            self.assertEqual(result["status"], "timeout")


if __name__ == "__main__":
    unittest.main()
