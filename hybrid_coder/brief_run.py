"""One private SQLite journal for planning, authoring, implementation and review."""

import json
import time

from .brief import encode
from .controller import Journal, artifact
from .live_worker import WorkerError, completion
from .plan import LIMITS, fields, parse_json, text
from .project001 import sha
from .workspace import unwrap_json


class Halt(Exception):
    """The actionable handoff is already durable."""


class BriefRun(Journal):
    def __init__(self, db, binding, root):
        self.tick = time.monotonic()
        super().__init__(db, binding)
        self.root = root
        self.policy = binding["budget"]
        self.calls = self.data.setdefault("calls", {})
        self.pins = self.data.setdefault("pins", {})
        self.data.setdefault("tasks_done", [])
        self.validate_pins()

    def validate_pins(self):
        root = self.root
        for path, digest in self.pins.items():
            if sha((root / path).read_bytes()) != digest:
                raise ValueError(
                    f"Changed pinned artifact {path}. Restore the original before resuming."
                )
        if len(self.calls) != self.data["submissions"]:
            raise ValueError("Inconsistent call history.")
        for call in self.calls.values():
            folder = root / call["folder"]
            for field, name in (("prompt_sha256", "prompt.txt"), ("reply_sha256", "reply.json")):
                if field in call and sha((folder / name).read_bytes()) != call[field]:
                    raise ValueError(f"Changed saved {name}.")
        if self.data.get("worker") and self.data.get("worker_sha256") not in (
            None,
            sha(encode(self.data["worker"])),
        ):
            raise ValueError("Saved worker settings changed.")

    def save(self):
        now = time.monotonic()
        elapsed = now - self.tick
        self.tick = now
        row = self.data
        row["active_seconds"] = row.get("active_seconds", 0) + elapsed
        if task := row.get("active_task"):
            costs = row.setdefault("task_seconds", {})
            costs[task] = costs.get(task, 0) + elapsed
        row["updated_at"] = time.time()
        super().save()

    def remaining(self):
        return self.policy["calls"] - len(self.calls)

    def seconds(self):
        row = self.data
        left = self.policy["seconds"] - row["active_seconds"]
        if task := row.get("active_task"):
            left = min(left, LIMITS["elapsed_seconds"] - row.get("task_seconds", {}).get(task, 0))
        return left - (time.monotonic() - self.tick)

    def stop(self, outcome, message):
        self.block(outcome, message)
        raise Halt

    def pin(self, path, content):
        data = encode(content)
        if path in self.pins and self.pins[path] != sha(data):
            raise ValueError(f"Changed inputs for {path}.")
        artifact(self.root / path, data)
        self.pins[path] = sha(data)
        self.save()

    def reject(self, key, reason):
        self.calls[key]["rejected"] = reason[:500]
        self.save()

    def generate(self, key, stage, skill, prompt, *, attempt=None):
        row = self.data
        digest = sha(prompt.encode())
        if key not in self.calls:
            if len(prompt.encode()) > 120000:
                self.stop(
                    "input_limit",
                    "Narrow the approved source or split this feature. Prompt exceeded 120 KB.",
                )
            reserve = int(stage not in ("review", "correction"))
            if self.remaining() <= reserve or self.seconds() <= 5 + 15 * reserve:
                self.stop(
                    "budget",
                    "Local call or active time budget exhausted. Review the saved progress before splitting the brief.",
                )
            try:
                worker = self.worker()
            except ValueError as exc:
                raise WorkerError(str(exc)) from exc
            row["worker_sha256"] = sha(encode(worker.identity))
            folder = (
                f"attempt-{attempt['number']:02d}" if attempt else f"call-{len(self.calls) + 1:02d}"
            )
            directory = self.root / folder
            directory.mkdir(mode=0o700, exist_ok=True)
            artifact(directory / "prompt.txt", prompt.encode())
            available = min(180, self.seconds() - 5 - 15 * reserve)
            if available <= 0:
                self.stop("budget", "No generation time remaining.")
            if attempt:
                row["attempts"].append(attempt)
            self.calls[key] = dict(
                stage=stage,
                folder=folder,
                skill_sha256=sha(skill.encode()),
                prompt_sha256=digest,
                started=time.time(),
                timeout=available,
                active_start=row["active_seconds"],
            )
            row.update(stage=stage, state="RUNNING", submissions=len(self.calls))
            self.save()
            print(
                f"Local {stage} ({key}) · call {len(self.calls)}/{self.policy['calls']}", flush=True
            )
            worker.generate(
                prompt, 101, directory / "reply.json", available, self.lease, direct_json=True
            )
        call = self.calls[key]
        if (
            call["prompt_sha256"] != digest
            or call["stage"] != stage
            or call["skill_sha256"] != sha(skill.encode())
        ):
            self.stop("binding", "Saved prompt or skill changed. Restore the original inputs.")
        path = self.root / call["folder"] / "reply.json"
        if not path.is_file():
            self.stop(
                "request_uncertain",
                "Request interrupted without a saved reply. Reconcile before starting a new run.",
            )
        raw = path.read_bytes()
        result, body = completion(json.loads(raw))
        if "reply_sha256" not in call:
            # A killed controller might have missed a transport's completed wall time.
            duration = max(0, min(call["timeout"], path.stat().st_mtime - call["started"]))
            charged = row["active_seconds"] - call["active_start"] + (time.monotonic() - self.tick)
            self.tick -= max(0, duration - charged)
            call.update(
                reply_sha256=sha(raw),
                seconds=duration,
                **result,
            )
            self.save()
        if result["status"] in ("timeout", "access_error", "request_uncertain"):
            self.stop(result["status"], result["detail"])
        return body

    def ask(self, key, stage, skill, context):
        body = self.generate(key, stage, skill, skill + "\n\n" + context)
        if not body:
            raise ValueError("Invalid or truncated completion. Return concise JSON.")
        result = parse_json(unwrap_json(body), "proposal")
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object.")
        if result.get("kind") == "blocked":
            fields(result, "kind reason question")
            self.data["decision"] = {
                "reason": text(result["reason"])[:300],
                "question": text(result["question"])[:300],
            }
            self.stop("worker_blocked", "Resolve the product decision in the private report.")
        return result

    def begin_task(self, task):
        self.data.update(stage="implementation", focus=task.id, active_task=task.id)
        self.save()
        return time.time() + self.seconds()

    def submit(self, task, number, prompt, source, digest, repair):
        from .plan import CODER_GUIDE

        stage = (
            "correction"
            if task.id == "review-correction"
            else "repair"
            if repair
            else "implementation"
        )
        attempt = dict(
            number=number,
            task=task.id,
            status="reserved",
            started_at=time.time(),
            source=str(source.relative_to(self.root)),
            source_sha256=digest,
            prompt_sha256=sha(prompt.encode()),
            prompt_bytes=len(prompt.encode()),
            direct_json=True,
        )
        self.generate(f"edit-{number}", stage, CODER_GUIDE.read_text(), prompt, attempt=attempt)
        return attempt

    def reconcile(self, attempt):
        from .plan import CODER_GUIDE

        key = f"edit-{attempt['number']}"
        call = self.calls[key]
        if "reply_sha256" not in call:
            self.generate(
                key,
                call["stage"],
                CODER_GUIDE.read_text(),
                (self.root / call["folder"] / "prompt.txt").read_text(),
            )
