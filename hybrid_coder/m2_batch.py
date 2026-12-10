"""Launch the frozen M2 comparison and prepare blinded review material."""

from contextlib import closing, contextmanager
import fcntl
import json
from pathlib import Path
import secrets
import sqlite3

from .controller import artifact
from .live_worker import LiveWorker, WorkerError, completion, settings
from .m2 import check_snapshot, current_candidate, run_job, safe_run_dir
from .project001 import CHECKS, sha, unique_keys


SCHEDULE = tuple((seed, condition) for seed in range(101, 106)
                 for condition in (("ordinary", "guided") if seed % 2 else ("guided", "ordinary")))
PAUSE = {"timeout", "request_uncertain", "access_error"}
INVALID = {"unexpected_baseline", "check_verifier_error"}


@contextmanager
def lock(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("a+b") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("An evaluation already holds the local lease.") from exc
        yield lease.fileno()


def probe(worker, root, lease):
    receipt = root / "probe-reply.json"
    reservation = root / "probe-binding.json"
    if reservation.is_file():
        if json.loads(reservation.read_bytes()) != worker.identity:
            raise WorkerError("Probe settings changed. Use a fresh evaluation directory.")
    else:
        artifact(reservation, json.dumps(worker.identity).encode())
        worker.generate("Reply with OK.", 101, receipt, 25, lease, max_tokens=64)
    if not receipt.is_file():
        raise WorkerError("Chat probe ended without a durable reply.")
    evidence, content = completion(json.loads(receipt.read_bytes()))
    if evidence["status"] != "received" or not content or not content.strip():
        raise WorkerError(evidence.get("detail", "Chat probe returned empty content."))
    print("Model discovery and chat probe succeeded.", flush=True)


def read_job(root):
    db = root / "record.sqlite3"
    if not db.is_file():
        return None
    with closing(sqlite3.connect(db)) as database:
        row = database.execute("SELECT data FROM trial WHERE id = 1").fetchone()
    return json.loads(row[0]) if row else None


def get_results(root):
    return {f"{seed}-{condition}": read_job(root / f"{seed}-{condition}") for seed, condition in SCHEDULE}


def prepare_review(root, records, csv):
    mapping_path = root / "review-map.json"
    if mapping_path.is_file():
        mapping = json.loads(mapping_path.read_bytes())
    else:
        jobs = []
        for name, record in {**records, "csv": csv}.items():
            diff = root / name / "candidate.diff"
            if record and diff.is_file():
                _, digest = current_candidate(record, root / name)
                jobs.append({"job": name, "candidate_sha256": digest, "diff_sha256": sha(diff.read_bytes())})
        secrets.SystemRandom().shuffle(jobs)
        mapping = {f"candidate-{number:02d}": job for number, job in enumerate(jobs, 1)}
    if mapping:
        (root / "blind").mkdir(exist_ok=True)
    for label, entry in mapping.items():
        diff = (root / entry["job"] / "candidate.diff").read_bytes()
        if sha(diff) != entry["diff_sha256"]:
            raise ValueError("A diff changed after the blinded review packet was prepared.")
        artifact(root / "blind" / f"{label}.diff", diff)
    artifact(mapping_path, json.dumps(mapping).encode())
    return mapping


def score(result, check):
    row = result.get(check, {})
    return f"{row['passed']}/{row['ran']}" if "passed" in row else "—"


def report(root, records, csv, mapping=None, decisions=None):
    mapping, decisions = mapping or {}, decisions or {}
    reviews = {entry["job"]: decisions.get(label, "pending") for label, entry in mapping.items()}
    lines = ["# M2 evaluation", "", "Jobs use fresh single-turn contexts, zero per-file approvals and zero automatic frontier calls.", ""]
    binding = next((record["binding"] for record in [*records.values(), csv] if record), None)
    if binding:
        identity = binding["worker"]
        lines.append(f"Worker `{identity['model']}` · configured context {identity['context_configured']} · "
                     f"temperature {identity['temperature']} · output cap {identity['max_tokens']} tokens · "
                     f"seed parameter {'sent' if identity['seed_sent'] else 'omitted'}.")
        lines.append("\nBackend version, quantization, seed behavior, peak VRAM and host offload were not reported by this adapter.")
        lines.append(f"\nController checkout `{binding['revision']}`. Each trial record binds the exact controller and verifier files.")
    lines.extend(("", "| Pair | Condition | First-pass accepted | Final checks | Final accepted | Attempts | Seconds | First failure |",
                  "| --- | --- | --- | --- | --- | ---: | ---: | --- |"))
    for seed, condition in SCHEDULE:
        name = f"{seed}-{condition}"
        record = records[name]
        if record is None:
            lines.append(f"| {seed} | {condition} | — | — | Pending | 0 | — | — |")
            continue
        attempts = record["attempts"]
        evidence = next((a["checks"] for a in reversed(attempts) if a.get("checks")), {})
        checks = " + ".join(score(evidence, check) for check in CHECKS)
        first = next((a.get("feedback", {}).get("case", a["status"]) for a in attempts
                      if a["status"] not in ("passed", "checking", "reserved")), "—")
        if first == "—" and record.get("outcome") not in (None, "checks_passed"):
            first = record["outcome"]
        verdict = reviews.get(name, "pending")
        accepted = verdict if record["state"] == "IN_REVIEW" else "no" if record["state"] == "BLOCKED" else "pending"
        accepted = {"accept": "yes", "reject": "no"}.get(accepted, accepted)
        first_pass = accepted if attempts and attempts[0]["status"] == "passed" else "no" if attempts else "—"
        seconds = f"{record['ended_at'] - record['started_at']:.1f}" if "ended_at" in record else "—"
        lines.append(f"| {seed} | {condition} | {first_pass} | {checks} | {accepted} | {len(attempts)} | {seconds} | {first} |")
    lines.extend(("", "The private trial records retain per-attempt elapsed time, provider token counts when returned, "
                  "and diagnostics. The batch performs no human or Codex edits to candidates.", "", "## Task-list CSV", ""))
    if csv:
        verdict = reviews.get("csv", "pending")
        lines.append(f"State `{csv['state']}` · {len(csv.get('tasks_done', []))}/3 tasks verified · "
                     f"{csv['submissions']} submissions · review {verdict}.")
        candidate, _ = current_candidate(csv, root / "csv")
        if candidate.name == "candidate":
            path = candidate.relative_to(root)
            lines.append(f"\nCandidate `{path}`. Run `python3 {path}/export_tasks.py TASKS.json` from the evaluation directory.")
        if csv["state"] == "IN_REVIEW":
            sample = csv["attempts"][-1]["checks"]["tests"]["sample"]
            lines.extend(("", "Observed CLI input and standard output.", "", "```json", sample["input"], "```",
                          "", "```csv", sample["output"].rstrip("\n"), "```"))
        elif csv.get("outcome"):
            lines.append(f"\nOutcome `{csv['outcome']}`. See the local record for the first failure and preserved attempt.")
    else:
        lines.append("Pending.")
    lines.extend(("", f"Review decisions recorded for {len(decisions)}/{len(mapping)} blinded diffs.", ""))
    artifact(root / "results.md", "\n".join(lines).encode())


def evaluate(source, root, continue_config, no_seed):
    root = safe_run_dir(root, source)
    worker = LiveWorker(settings(continue_config), no_seed)
    print(f"Discovered Qwen model {worker.identity['model']}", flush=True)
    endpoint = Path.home() / ".cache/hybrid-coder/leases" / worker.identity["origin_digest"]
    with lock(endpoint) as lease, lock(root / "batch.lock"):
        worker.endpoint_lease = lease
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        probe(worker, root, lease)
        records = get_results(root)
        for seed, condition in SCHEDULE:
            name = f"{seed}-{condition}"
            previous = records[name]
            records[name] = result = run_job(root / name, "vibe", worker, source, condition, seed)
            report(root, records, read_job(root / "csv"))
            if result["outcome"] in INVALID or (result["outcome"] in PAUSE and not (previous and "ended_at" in previous)):
                raise WorkerError(f"Evaluation stopped at {name}. {result['reason']} Results: {root / 'results.md'}")
        csv = run_job(root / "csv", "csv", worker)
        mapping = prepare_review(root, records, csv)
        review_path = root / "review-decisions.json"
        decisions = json.loads(review_path.read_bytes()) if review_path.is_file() else {}
        report(root, records, csv, mapping, decisions)
    print(f"Results: {root / 'results.md'}")
    if mapping:
        print(f"Blinded diffs: {root / 'blind'}")
    return 0 if csv["state"] == "IN_REVIEW" else 1


def review(root, decisions_path):
    root = safe_run_dir(root)
    with lock(root / "batch.lock"):
        mapping = json.loads((root / "review-map.json").read_bytes())
        decisions = json.loads(decisions_path.read_bytes(), object_pairs_hook=unique_keys)
        if (not isinstance(decisions, dict) or decisions.keys() != mapping.keys()
                or any(verdict not in ("accept", "reject") for verdict in decisions.values())):
            raise ValueError("Supply one accept or reject decision per blinded label.")
        for label, entry in mapping.items():
            job = root / entry["job"]
            record = read_job(job)
            candidate, digest = current_candidate(record, job)
            if digest != entry["candidate_sha256"] or sha((root / "blind" / f"{label}.diff").read_bytes()) != entry["diff_sha256"]:
                raise ValueError("A reviewed diff or its candidate changed.")
            check_snapshot(candidate, digest)
        artifact(root / "review-decisions.json", json.dumps(decisions, sort_keys=True).encode())
        report(root, get_results(root), read_job(root / "csv"), mapping, decisions)
    print(f"Reviewed results: {root / 'results.md'}")
