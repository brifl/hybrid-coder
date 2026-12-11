import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from hybrid_coder.live_worker import LiveWorker
from hybrid_coder.project001 import ROOT
from hybrid_coder.start import git_credentials, load_env, repo_identity
from test_m2 import endpoint


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True, stderr=subprocess.PIPE).strip()


class SettingsTests(unittest.TestCase):
    def test_dotenv_handles_windows_lines_and_literal_values(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            path = Path(tmp) / ".env"
            marker = Path(tmp) / "unexpected"
            path.write_bytes((f'\ufeffHYBRID_CODER_ROOT="/tmp/a b"\r\n'
                              f'GITHUB_TOKEN="$(touch {marker})"\r\n'
                              'HYBRID_CODER_BRANCH=main # default\r\n'
                              'HYBRID_CODER_API_KEY=secret#part\r\n').encode())
            os.environ["HYBRID_CODER_BRANCH"] = "work"
            load_env(path)
            self.assertEqual(os.environ["HYBRID_CODER_ROOT"], "/tmp/a b")
            self.assertEqual(os.environ["HYBRID_CODER_BRANCH"], "work")
            self.assertEqual(os.environ["GITHUB_TOKEN"], f"$(touch {marker})")
            self.assertEqual(os.environ["HYBRID_CODER_API_KEY"], "secret#part")
            self.assertFalse(marker.exists())

    def test_git_token_is_provided_via_temporary_helper(self):
        with patch.dict(os.environ, {"GITHUB_TOKEN": "fixture-token", "GIT_ASKPASS": "previous"}):
            with git_credentials():
                helper = os.environ["GIT_ASKPASS"]
                self.assertNotIn("fixture-token", Path(helper).read_text())
                username = subprocess.check_output([helper, "Username for remote"], text=True).strip()
                password = subprocess.check_output([helper, "Password for remote"], text=True).strip()
                self.assertEqual((username, password), ("x-access-token", "fixture-token"))
            self.assertFalse(Path(helper).exists())
            self.assertEqual(os.environ["GIT_ASKPASS"], "previous")

    def test_github_ssh_and_https_match_existing_checkout(self):
        self.assertEqual(repo_identity("git@github.com:brifl/example.git"),
                         repo_identity("https://github.com/brifl/example.git"))

    def test_model_can_be_discovered_or_selected_for_other_local_servers(self):
        response = {"status": "received", "body": json.dumps({"data": [{"id": "local-model"}]})}
        with patch("hybrid_coder.live_worker.request", return_value=response):
            worker = LiveWorker({"base": "http://localhost:1234/v1", "key": None})
            self.assertEqual(worker.identity["model"], "local-model")
        response["body"] = json.dumps({"data": [{"id": "other"}, {"id": "selected"}]})
        with patch("hybrid_coder.live_worker.request", return_value=response):
            worker = LiveWorker({"base": "http://localhost:1234/v1", "key": None, "model": "selected"})
            self.assertEqual(worker.identity["model"], "selected")


@unittest.skipUnless(Path("/usr/bin/bwrap").is_file(), "WSL/Linux required")
class StartTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.author = self.root / "tool-author"
        self.author.mkdir()
        for directory in ("hybrid_coder", "bin", "projects/001-vibe-handoff"):
            shutil.copytree(ROOT / directory, self.author / directory, ignore=shutil.ignore_patterns("__pycache__"))
        for file in ("hybrid-coder-start.sh", ".env.example", ".gitattributes"):
            shutil.copyfile(ROOT / file, self.author / file)
        for file in ("hybrid-coder-start.sh", "bin/hybrid-coder"):
            (self.author / file).chmod(0o755)
        (self.author / ".gitignore").write_text(".env\n", encoding="utf-8")
        self.init(self.author)
        git(self.author, "add", ".")
        git(self.author, "commit", "-m", "Controller snapshot")
        self.tool_remote = self.root / "tool.git"
        git(self.root, "clone", "--bare", str(self.author), str(self.tool_remote))
        git(self.author, "remote", "add", "origin", str(self.tool_remote))
        self.tool = self.root / "tool"
        git(self.root, "clone", str(self.tool_remote), str(self.tool))
        self.target_author = self.root / "target-author"
        self.target_author.mkdir()
        self.init(self.target_author)
        self.write_plan("first", "hello.py", "hello\n")
        self.target_remote = self.root / "app.git"
        git(self.root, "clone", "--bare", str(self.target_author), str(self.target_remote))
        git(self.target_author, "remote", "add", "origin", str(self.target_remote))
        self.environment = {key: value for key, value in os.environ.items()
                            if key not in ("GITHUB_TOKEN",) and not key.startswith("HYBRID_CODER_")}
        self.environment.update(HOME=str(self.root / "home"), XDG_STATE_HOME=str(self.root / "state"))
        self.target = self.root / "projects with spaces/app"

    @staticmethod
    def init(directory):
        git(directory, "init", "--initial-branch=main")
        git(directory, "config", "user.name", "Fixture")
        git(directory, "config", "user.email", "fixture@localhost")

    def write_plan(self, milestone, filename, stdout):
        plan_dir = self.target_author / ".hybrid"
        (plan_dir / "checks").mkdir(parents=True, exist_ok=True)
        (self.target_author / "design.md").write_text(f"Implement {filename} to print {stdout!r}.\n", encoding="utf-8")
        plan = {"version": 1, "milestone": milestone, "design_docs": ["design.md"], "review": "mechanical",
                "acceptance": [{"id": "A1", "requirement": f"Print {stdout!r}."}],
                "tasks": [{"id": "cli", "objective": "Implement the CLI.", "context": [],
                           "write_paths": [filename], "checks": ["cli"]}],
                "checks": [{"id": "cli", "profile": "python-cli", "fixture": ".hybrid/checks/cli.json", "covers": ["A1"]}]}
        fixture = {"entrypoint": filename, "cases": [
            {"id": "output", "args": [], "stdin": "", "stdout": stdout, "stderr": "", "exit": 0},
        ]}
        (plan_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (plan_dir / "checks/cli.json").write_text(json.dumps(fixture), encoding="utf-8")
        git(self.target_author, "add", ".")
        git(self.target_author, "commit", "-m", f"Plan {milestone}")

    def configure(self, port):
        (self.tool / ".env").write_bytes((
            f'HYBRID_CODER_ROOT="{self.target.parent}"\r\n'
            f'HYBRID_CODER_BASE_URL=http://127.0.0.1:{port}/v1\r\n'
            'GITHUB_TOKEN=fixture-private-token\r\n'
        ).encode())

    def launch(self):
        return subprocess.run([str(self.tool / "hybrid-coder-start.sh"), str(self.target_remote)],
                              cwd=self.root, env=self.environment, capture_output=True, text=True, timeout=45)

    def test_clone_update_next_milestone_and_repeat_from_one_argument(self):
        def create(path, code):
            return json.dumps({"kind": "edit", "edits": [{"op": "create", "path": path, "content": code}]})

        with endpoint([create("hello.py", "print('hello')\n"), create("bye.py", "print('bye')\n")]) as (_, posts, port):
            self.configure(port)
            first = self.launch()
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            self.assertIn("PUBLISHED", first.stdout)
            self.assertTrue((self.root / "home/.local/bin/hybrid-coder").is_symlink())
            published = git(self.target_remote, "rev-parse", "refs/heads/main")
            (self.author / "updated.txt").write_text("Updated controller\n", encoding="utf-8")
            git(self.author, "add", "updated.txt")
            git(self.author, "commit", "-m", "Controller update")
            git(self.author, "push", "origin", "main")
            repeat = self.launch()
            self.assertEqual(repeat.returncode, 0, repeat.stdout + repeat.stderr)
            self.assertEqual(git(self.tool, "rev-parse", "HEAD"), git(self.author, "rev-parse", "HEAD"))
            self.assertEqual(git(self.target, "rev-parse", "HEAD"), published)
            self.assertTrue((self.tool / ".env").is_file())
            self.assertEqual(len(posts), 1)
            git(self.target_author, "pull", "--ff-only", "origin", "main")
            self.write_plan("second", "bye.py", "bye\n")
            git(self.target_author, "push", "origin", "main")
            next_run = self.launch()
            self.assertEqual(next_run.returncode, 0, next_run.stdout + next_run.stderr)
            self.assertIn("Starting milestone second", next_run.stdout)
            self.assertEqual(len(posts), 2)
            self.assertNotIn("fixture-private-token", first.stdout + repeat.stdout + next_run.stdout)
            self.assertNotIn("fixture-private-token", (self.target / ".git/config").read_text())
            (self.target / "local-edit.txt").write_text("Keep this\n", encoding="utf-8")
            blocked = self.launch()
            self.assertEqual(blocked.returncode, 2, blocked.stdout + blocked.stderr)
            self.assertIn("local changes", blocked.stderr)
            self.assertEqual((self.target / "local-edit.txt").read_text(), "Keep this\n")
            self.assertEqual(len(posts), 2)

    def test_checkout_directory_collision_is_reported(self):
        self.configure(1)
        self.target.mkdir(parents=True)
        (self.target / "keep.txt").write_text("keep\n", encoding="utf-8")
        blocked = self.launch()
        self.assertEqual(blocked.returncode, 2)
        self.assertTrue((self.target / "keep.txt").is_file())
