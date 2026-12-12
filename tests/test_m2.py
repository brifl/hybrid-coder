import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from hybrid_coder.live_worker import LiveWorker
from hybrid_coder.m2 import run_job
from hybrid_coder.m2_batch import SCHEDULE, probe, prepare_review, report, review
from hybrid_coder.project001 import RUNNER, scripted_response
from hybrid_coder.sandbox import run_isolated


@contextlib.contextmanager
def endpoint(replies, delay=0, *, authorize=None, model="qwen-test-fixture"):
    posts = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_json(self, value):
            data = json.dumps(value).encode()
            self.send_response(200)
            self.end_headers()
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write(data)

        def allowed(self):
            if authorize is None or authorize(self.headers):
                return True
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b"private gateway error")
            return False

        def do_GET(self):
            if self.allowed():
                self.send_json({"data": [{"id": model}]})

        def do_POST(self):
            if not self.allowed():
                return
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            posts.append(payload)
            text = replies[len(posts) - 1]
            time.sleep(delay)
            if isinstance(text, int):
                self.send_response(text)
                self.end_headers()
                return
            if isinstance(text, dict):
                self.send_json(text)
                return
            self.send_json({"choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                            "usage": {"prompt_tokens": 23, "completion_tokens": 19}})

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield LiveWorker({"base": f"http://127.0.0.1:{server.server_port}/v1", "key": None}), posts, server.server_port
        finally:
            server.shutdown()
            thread.join()


def create(path, content):
    return json.dumps({"kind": "edit", "edits": [{"op": "create", "path": path, "content": content}]})


# Responses from an HTTP test double. These files are created only in the test's disposable run.
EXPORTER = '''import csv
import io

def export_tasks(tasks):
    if not isinstance(tasks, list):
        raise ValueError("expected array")
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\\n")
    writer.writerow(("title", "completed"))
    for task in tasks:
        if (not isinstance(task, dict) or set(task) != {"title", "completed"}
                or not isinstance(task["title"], str) or not task["title"] or type(task["completed"]) is not bool):
            raise ValueError("invalid task")
        writer.writerow((task["title"], str(task["completed"]).lower()))
    return output.getvalue()
'''
CLI = '''import json
from pathlib import Path
import sys
from exporter import export_tasks

if __name__ == "__main__":
    try:
        data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        sys.stdout.write(export_tasks(data))
    except (OSError, ValueError, IndexError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2)
'''
WORKER_TESTS = '''import unittest
from exporter import export_tasks

class ExportTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(export_tasks([]), "title,completed\\n")

    def test_commas(self):
        self.assertIn('"a,b"', export_tasks([{"title": "a,b", "completed": False}]))

    def test_invalid(self):
        with self.assertRaises(ValueError):
            export_tasks([{}])
'''


class TransportTests(unittest.TestCase):
    def test_generation_wall_timeout_is_saved(self):
        with endpoint(["delayed"], delay=0.7) as (worker, posts, _), tempfile.TemporaryDirectory() as tmp:
            reply = Path(tmp) / "reply.json"
            with tempfile.TemporaryFile() as lease:
                worker.generate("test timeout", 101, reply, 0.35, lease.fileno())
            self.assertEqual(json.loads(reply.read_bytes())["status"], "timeout")
            self.assertEqual(len(posts), 1)

    def test_probe_receipt_is_reused(self):
        with endpoint(["OK"]) as (worker, posts, _), tempfile.TemporaryDirectory() as tmp:
            with tempfile.TemporaryFile() as lease:
                probe(worker, Path(tmp), lease.fileno())
                probe(worker, Path(tmp), lease.fileno())
            self.assertEqual(len(posts), 1)
            self.assertEqual(posts[0]["max_tokens"], 64)
            self.assertNotIn("chat_template_kwargs", posts[0])
            self.assertNotIn("response_format", posts[0])

    def test_resuming_a_timed_out_job_never_repeats_its_call(self):
        with endpoint(["delayed"], delay=0.7) as (worker, posts, _), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "csv"
            generate = worker.generate
            with patch.object(worker, "generate", side_effect=lambda prompt, seed, output, timeout, lease:
                              generate(prompt, seed, output, 0.35, lease)):
                first = run_job(root, "csv", worker)
                second = run_job(root, "csv", worker)
            self.assertEqual(first["outcome"], "timeout")
            self.assertEqual(first, second)
            self.assertEqual(len(posts), 1)


@unittest.skipUnless(Path("/usr/bin/bwrap").is_file(), "Bubblewrap required for isolated integration tests")
class JobTests(unittest.TestCase):
    def test_verifier_is_read_only_and_has_no_host_network_or_secrets(self):
        with endpoint([]) as (_, posts, port), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            verifier = root / "verifier.py"
            target = root / "target"
            target.mkdir()
            verifier.write_text(f'''import os, socket
from pathlib import Path
assert not Path('/mnt/c').exists()
assert not Path('/proc').exists()
assert 'HYBRID_CODER_API_KEY' not in os.environ
for path in ('/verify.py', '/target/new'):
    try:
        open(path, 'a').close()
    except OSError:
        pass
    else:
        raise AssertionError(path)
try:
    socket.create_connection(('127.0.0.1', {port}), timeout=0.5)
except OSError:
    print('isolated')
else:
    raise AssertionError('host network visible')
''', encoding="utf-8")
            with patch.dict(os.environ, {"HYBRID_CODER_API_KEY": "fixture-only"}):
                status, out, diagnostic = run_isolated(target, verifier, [], 3)
            self.assertEqual((status, out), (0, b"isolated\n"), diagnostic)
            self.assertEqual(posts, [])

    def test_three_csv_tasks_advance_with_fresh_context_and_real_black_box_checks(self):
        replies = [create("exporter.py", EXPORTER), create("export_tasks.py", CLI), create("test_exporter.py", WORKER_TESTS)]
        with endpoint(replies) as (worker, posts, _), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            record = run_job(root / "csv", "csv", worker)
            self.assertEqual(record["state"], "IN_REVIEW", record)
            self.assertEqual(record["tasks_done"], ["exporter", "cli", "tests"])
            self.assertEqual(len(posts), 3)
            self.assertTrue(all(len(post["messages"]) == 1 for post in posts))
            self.assertNotIn("test_exporter.py", posts[0]["messages"][0]["content"])
            self.assertEqual(record["attempts"][-1]["checks"]["tests"]["passed"], 5)
            self.assertEqual(record["attempts"][-1]["checks"]["tests"]["sample"]["output"],
                             'title,completed\n"Edit, then say ""done""",false\n')
            records = {f"{seed}-{condition}": None for seed, condition in SCHEDULE}
            mapping = prepare_review(root, records, record)
            report(root, records, record, mapping)
            self.assertEqual(mapping["candidate-01"]["job"], "csv")
            decisions = root / "decisions.json"
            decisions.write_text('{"candidate-01":"accept"}', encoding="utf-8")
            review(root, decisions)
            self.assertIn("Review decisions recorded for 1/1", (root / "results.md").read_text(encoding="utf-8"))
            (root / "blind/candidate-01.diff").write_text("changed", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "reviewed diff or its candidate changed"):
                review(root, decisions)

    def test_project001_repair_and_resume_do_not_repeat_completed_model_call(self):
        if not os.environ.get("HYBRID_CODER_TEST_SOURCE"):
            self.skipTest("Set HYBRID_CODER_TEST_SOURCE to a checkout with the pinned fixture")
        source = Path(os.environ["HYBRID_CODER_TEST_SOURCE"])
        no_fix = json.dumps({"kind": "edit", "edits": [{"path": RUNNER, "before": "Continuous loop helper:",
                                                       "after": "Continuous loop helper for this fixture:"}]})
        with endpoint([no_fix, scripted_response("repair").decode()]) as (worker, posts, _), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "vibe"
            generate = worker.generate

            def interrupt_after_receipt(*args):
                generate(*args)
                raise KeyboardInterrupt

            with patch.object(worker, "generate", interrupt_after_receipt), self.assertRaises(KeyboardInterrupt):
                run_job(root, "vibe", worker, source, "guided", 101)
            self.assertTrue((root / "attempt-01/reply.json").is_file())
            self.assertFalse((root / "attempt-01/candidate").exists())
            result = run_job(root, "vibe", worker, source, "guided", 101)
            self.assertEqual(result["state"], "IN_REVIEW", result)
            self.assertEqual([attempt["status"] for attempt in result["attempts"]], ["failed", "passed"])
            self.assertEqual(len(posts), 2)
            prompt = posts[1]["messages"][0]["content"]
            self.assertIn("Continuous loop helper for this fixture:", prompt)
            self.assertIn("Expected: distinct prefixed stdout reports cause controlled exit 2", prompt)
            self.assertIn("Observed: AssertionError: 0 != 2", prompt)
            self.assertEqual([post["seed"] for post in posts], [101, 101])
            self.assertEqual(run_job(root, "vibe", worker, source, "guided", 101), result)
            self.assertEqual(len(posts), 2)


if __name__ == "__main__":
    unittest.main()
