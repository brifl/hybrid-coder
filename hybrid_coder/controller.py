"""One bounded, resumable Project 001 trial."""

from contextlib import closing
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

from .checks import run_check
from .project001 import CHECKS, ROOT, RUNNER, VERIFIER, load_manifest, prompt_input, scripted_response, sha
from .workspace import apply_edits, candidate_diff, decode_response, export_base, snapshot, tree_hash


class Journal:
    def __init__(self, database, binding):
        self.database = database
        self.after_save = None
        database.execute("CREATE TABLE IF NOT EXISTS trial (id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
        row = database.execute("SELECT data FROM trial WHERE id = 1").fetchone()
        if row:
            self.data = json.loads(row[0])
            if self.data["binding"] != binding:
                raise ValueError("Trial inputs changed. Use a new run directory.")
        else:
            self.data = {"binding": binding, "state": "QUEUED", "started_at": time.time(),
                         "checks": {"baseline": {}, "candidate": {}}, "attempts": [], "submissions": 0}
            self.save()

    def save(self):
        with self.database:
            self.database.execute("INSERT OR REPLACE INTO trial VALUES (1, ?)", (json.dumps(self.data),))
        if self.after_save:
            self.after_save(self.data)

    def block(self, outcome, reason):
        self.data.update(state="BLOCKED", outcome=outcome, reason=reason)
        self.save()


def artifact(path, data):
    if path.exists() and path.read_bytes() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(data)
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def remaining(record):
    return record["started_at"] + record["binding"]["limits"]["elapsed_seconds"] - time.time()


def check_stage(journal, source, stage, lease):
    record = journal.data
    verifier_digest = record["binding"]["verifier_sha256"]
    results = record["checks"][stage]
    expected_tree = record["input"]["tree_sha256"] if stage == "baseline" else record["candidate_sha256"]
    for check, (count, _) in CHECKS.items():
        if check in results:
            continue
        available = remaining(record)
        if available <= 0:
            journal.block("timeout", f"Trial deadline elapsed before {stage} {check}.")
            return False
        attempt = {"stage": stage, "check": check, "status": "running", "started_at": time.time()}
        record["attempts"].append(attempt)
        record["state"] = "CHECKING"
        journal.save()
        try:
            if sha(VERIFIER.read_bytes()) != verifier_digest:
                raise ValueError("Verifier changed during the trial.")
            result = run_check(source, expected_tree, VERIFIER, stage, check, count, min(60, available), lease)
            if sha(VERIFIER.read_bytes()) != verifier_digest:
                raise ValueError("Verifier changed during the check.")
        except KeyboardInterrupt:
            attempt.update(status="interrupted", ended_at=time.time())
            journal.save()
            raise
        except (OSError, ValueError) as exc:
            result = {"status": "verifier_error", "detail": str(exc)}
        attempt.update(status=result["status"], ended_at=time.time())
        results[check] = result
        if result["status"] in ("timeout", "verifier_error"):
            journal.block(result["status"], f"{stage.capitalize()} {check} did not complete validly.")
            return False
        journal.save()
    return True


def advance(journal, base, base_entries, candidate, response, task, lease):
    record = journal.data
    if record["state"] in ("BLOCKED", "IN_REVIEW"):
        return
    if record["attempts"] and record["attempts"][-1]["status"] == "running":
        record["attempts"][-1].update(status="interrupted", ended_at=time.time())
        journal.save()
    if not check_stage(journal, base, "baseline", lease):
        return

    if not record["submissions"]:
        if remaining(record) <= 0:
            journal.block("timeout", "Trial deadline elapsed before the scripted submission.")
            return
        record.update(state="RUNNING", submissions=1, candidate_sha256=record["input"]["tree_sha256"])
        try:
            reply = decode_response(response, task["write_paths"])
            if reply["kind"] == "edit":
                record["candidate_sha256"] = apply_edits(base, base_entries, candidate, reply["edits"])
        except ValueError as exc:
            journal.block("rejected", str(exc))
            return
        if reply["kind"] == "blocked":
            record["question"] = reply["question"]
            journal.block("worker_blocked", reply["reason"])
            return
        journal.save()

    if not check_stage(journal, candidate, "candidate", lease):
        return
    if any(result["status"] == "failed" for result in record["checks"]["candidate"].values()):
        journal.block("candidate_failed", "The candidate failed required checks.")
    else:
        record.update(state="IN_REVIEW", outcome="verified", reason="Independent review is pending.")
        journal.save()


def write_report(run_dir, record, base, candidate, paths):
    binding = record["binding"]
    lines = [f"# Project 001 · {binding['condition']} / {binding['script']}", "",
             f"**{record['state']}** · {record.get('reason', 'Resume this trial to finish verification.')}", "",
             f"Pinned base `{binding['target']['base_commit']}`. Evidence from an offline scripted control.", "",
             "| Snapshot | Check | Criteria | Result |", "| --- | --- | --- | --- |"]
    for stage, results in record["checks"].items():
        for check, (_, covers) in CHECKS.items():
            result = results.get(check, {})
            score = f"{result['passed']}/{result['ran']}" if "ran" in result else result.get("status", "pending")
            lines.append(f"| {stage} | `{check}` | {', '.join(covers)} | {score} |")
    lines.extend(("", f"Scripted submissions {record['submissions']} · Check starts {len(record['attempts'])}"))
    if "input" in record:
        lines.append(f"\nPrompt SHA-256 `{record['input']['prompt_sha256']}`")
    if "candidate_sha256" in record:
        lines.append(f"\nCandidate tree SHA-256 `{record['candidate_sha256']}`")
        if record["candidate_sha256"] != record["input"]["tree_sha256"]:
            if tree_hash(snapshot(candidate)) != record["candidate_sha256"]:
                raise ValueError("Candidate changed since the recorded submission. Use a new run directory.")
            artifact(run_dir / "candidate.diff", candidate_diff(base, candidate, paths))
            lines.append("\n[Candidate diff](candidate.diff)")
    if "question" in record:
        lines.append(f"\n{record['question']}")
    lines.append("\n[Trial record](record.sqlite3) contains input identities, check receipts and diagnostics.")
    artifact(run_dir / "report.md", ("\n".join(lines) + "\n").encode())


def trial(manifest, source_repo, run_dir, condition, script):
    task, manifest_digest = load_manifest(manifest)
    source_repo, run_dir = source_repo.resolve(), run_dir.resolve()
    for directory in (ROOT, source_repo):
        if run_dir.is_relative_to(directory) or directory.is_relative_to(run_dir):
            raise ValueError("The run directory must be separate from the controller and source checkouts.")
    response = scripted_response(script)
    controller = {path.name: sha(path.read_bytes()) for path in Path(__file__).parent.glob("*.py")}
    binding = {
        "trial": str(run_dir), "target": task["target"], "manifest_sha256": manifest_digest,
        "condition": condition, "script": script, "response_sha256": sha(response),
        "verifier_sha256": sha(VERIFIER.read_bytes()), "controller": controller, "limits": task["limits"],
        "python": sys.version, "executable": sys.executable,
        "platform": [os.uname().sysname, os.uname().release, os.uname().machine],
        "authorization": {"uid": os.getuid(), "source_repo": str(source_repo),
                          "operations": ["export-pinned-source", "apply-scripted-edit", "run-fixed-checks"]},
    }
    run_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (run_dir / "run.lock").open("a+b") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(f"Trial is already running: {run_dir}") from exc
        with closing(sqlite3.connect(run_dir / "record.sqlite3")) as database:
            journal = Journal(database, binding)
            record = journal.data
            base, candidate = run_dir / "base", run_dir / "candidate"
            if record["state"] == "BLOCKED" and "input" not in record:
                write_report(run_dir, record, base, candidate, task["write_paths"])
                return record
            try:
                if "input" not in record:
                    available = remaining(record)
                    if available <= 0:
                        raise subprocess.TimeoutExpired("pinned source export", 0)
                    try:
                        export_base(source_repo, base, min(30, available))
                    except (OSError, ValueError) as exc:
                        journal.block("source_error", str(exc))
                        write_report(run_dir, record, base, candidate, task["write_paths"])
                        return record
                base_entries = snapshot(base)
                source = (base / RUNNER).read_bytes()
                prompt = prompt_input(source, condition)
                inputs = {"tree_sha256": tree_hash(base_entries), "context_sha256": {RUNNER: sha(source)},
                          "prompt_sha256": sha(prompt)}
                if "input" in record and inputs != record["input"]:
                    raise ValueError("Source or prompt inputs changed. Use a new run directory.")
                artifact(run_dir / "prompt.txt", prompt)
                if "input" not in record:
                    record.update(state="RUNNING", input=inputs)
                    journal.save()
                if record.get("candidate_sha256", inputs["tree_sha256"]) != inputs["tree_sha256"]:
                    if tree_hash(snapshot(candidate)) != record["candidate_sha256"]:
                        raise ValueError("Candidate changed since the recorded submission. Use a new run directory.")
                advance(journal, base, base_entries, candidate, response, task, lease.fileno())
            except subprocess.TimeoutExpired:
                journal.block("timeout", "Pinned source export timed out.")
            except KeyboardInterrupt:
                write_report(run_dir, record, base, candidate, task["write_paths"])
                raise
            write_report(run_dir, record, base, candidate, task["write_paths"])
            return record
