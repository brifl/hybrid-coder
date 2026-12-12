"""Project 003. Historical controls and scoring never enter either worker repository."""

import hashlib
import json
import os
import shutil
import time

from .brief import BRIEF, create_profile, encode
from .controller import artifact
from .implement import implement
from .m2 import safe_run_dir, check_snapshot, current_candidate
from .m2_batch import lock
from .plan import VERIFIER, fixture
from .plan_git import git
from .project001 import ROOT, sha
from .sandbox import run_isolated
from .start import load_env
from .workspace import export_tree, snapshot, tree_hash

PROJECT = ROOT / "projects/003-setgo-replay"


def pinned(source, revision, blobs, target):
    commit = revision["commit"]
    if git(source, "rev-parse", commit + "^{tree}").decode().strip() != revision["tree"]:
        raise ValueError("Unexpected replay tree.")
    export_tree(source, commit, target, 60, list(blobs))
    paths = {name for name, (_, blob) in snapshot(target).items() if blob}
    if paths != blobs.keys():
        raise ValueError("Unexpected replay export paths.")
    for path, expected in blobs.items():
        data = (target / path).read_bytes()
        oid = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        if (
            oid != expected
            or git(source, "rev-parse", f"{commit}:{path}").decode().strip() != expected
        ):
            raise ValueError("Unexpected replay blob.")


def score(root, label, app, digest, pack, manifest, original=False):
    """Use a new read-only composite export. No feedback channel or automatic reruns."""
    check_snapshot(app, digest)
    overlay = root / (label + "-sandbox")
    entries = snapshot(pack)
    if any((app / name).exists() for name, (_, blob) in entries.items() if blob):
        raise ValueError("Evaluator file collision.")
    if not overlay.exists():
        shutil.copytree(app, overlay)
        shutil.copytree(pack, overlay, dirs_exist_ok=True)
    expected = {**snapshot(app), **entries}
    if snapshot(overlay) != expected:
        raise ValueError("Invalid verification overlay.")
    receipt = root / (label + "-score.json")
    binding = dict(candidate=digest, pack=tree_hash(entries), manifest=sha(encode(manifest)))
    result = dict(binding=binding, cases={}, seconds=0)
    if receipt.exists():
        result = json.loads(receipt.read_bytes())
        if result["binding"] != binding or result.get("pending"):
            raise ValueError(
                "Changed scoring inputs or interrupted case. Reconcile the private score receipt."
            )
    tally = {"regression": 0, "feature": 0}
    for group in manifest["groups"]:
        if original and group["group"] != "regression":
            continue
        spec = fixture(pack, group["fixture"])
        if spec["entrypoint"] != group["entrypoint"] or len(spec["cases"]) != group["cases"]:
            raise ValueError("Unexpected replay check shape.")
        for case in spec["cases"]:
            key = group["id"] + "/" + case["id"]
            if key not in result["cases"]:
                result["pending"] = key
                artifact(receipt, encode(result))
                start = time.monotonic()
                status, out, err = run_isolated(
                    overlay,
                    VERIFIER,
                    [spec["entrypoint"], *case["args"]],
                    10,
                    input_data=case["stdin"].encode(),
                    hide_plan=True,
                )
                result["seconds"] += time.monotonic() - start
                valid = status is not None and not err.startswith(
                    ("bwrap:", "prlimit:", "Isolated verifier")
                )
                passed = valid and (status, out, err) == (
                    case["exit"],
                    case["stdout"].encode(),
                    case["stderr"],
                )
                result["cases"][key] = dict(
                    passed=passed, valid=valid, exit=status, stdout=out.hex(), stderr=err
                )
                result.pop("pending")
                artifact(receipt, encode(result))
            tally[group["group"]] += int(result["cases"][key]["passed"])
    if snapshot(overlay) != expected or len(result["cases"]) != (40 if original else 60):
        raise ValueError("Incomplete verification overlay or scoring receipts.")
    check_snapshot(app, digest)
    result["tally"] = tally
    artifact(receipt, encode(result))
    if label.startswith("control") and not all(c["valid"] for c in result["cases"].values()):
        raise ValueError("Control infrastructure failed.")
    print(label, tally, flush=True)
    return tally


def controls(source, root, manifest):
    base = manifest["base"]
    positive = manifest["positive_control"]
    evaluation = manifest["evaluation"]
    pinned(source, base, base["source_blobs"], root / "m2")
    pinned(source, base, base["control_blobs"], root / "original")
    pinned(source, positive, positive["source_blobs"], root / "historical")
    pinned(source, evaluation, evaluation["check_blobs"], root / "held-out")
    for name, app, pack, expected in [
        ("original", "m2", "original", (40, 0)),
        ("positive", "historical", "held-out", (40, 20)),
        ("negative", "m2", "held-out", (39, 0)),
    ]:
        tree = root / app
        counts = score(
            root,
            "control-" + name,
            tree,
            tree_hash(snapshot(tree)),
            root / pack,
            manifest,
            pack == "original",
        )
        if (counts["regression"], counts["feature"]) != expected:
            raise ValueError(f"{name} control invalid. No model calls permitted.")


def arm(root, label):
    directory = root / label
    directory.mkdir(exist_ok=True)
    checkout = directory / "app"
    remote = directory / "local.git"
    os.environ.update(
        XDG_CONFIG_HOME=str(directory / "config"), XDG_STATE_HOME=str(directory / "state")
    )
    if not (directory / "ready").exists():
        shutil.copytree(root / "m2", checkout)
        (checkout / ".hybrid").mkdir()
        shutil.copyfile(PROJECT / "brief.md", checkout / BRIEF)
        git(directory, "init", "--bare", "--template=", "--initial-branch=main", str(remote))
        git(checkout, "init", "--template=", "--initial-branch=main")
        git(checkout, "remote", "add", "origin", str(remote))
        git(checkout, "add", "--", BRIEF, *sorted(snapshot(root / "m2")))
        git(
            checkout,
            "-c",
            "user.name=Hybrid Coder",
            "-c",
            "user.email=local@example.invalid",
            "commit",
            "--no-gpg-sign",
            "-m",
            "Feature brief",
        )
        git(checkout, "push", "origin", "main")
        context = (PROJECT / "public-interface.md").read_text() if label == "B" else ""
        create_profile(checkout, "main", pattern="setgo_*.py", context=context)
        artifact(directory / "ready", git(remote, "rev-parse", "main"))
    if (
        git(checkout, "remote", "get-url", "origin").decode().strip() != str(remote)
        or git(remote, "rev-parse", "main") != (directory / "ready").read_bytes()
    ):
        raise ValueError("Unexpected synthetic origin or head.")
    print(f"Development arm {label}", flush=True)
    run, row = implement(checkout, "main", None, False)
    if row["state"] not in ("IN_REVIEW", "BLOCKED"):
        raise ValueError(f"Reconcile {label} before scoring. See {run / 'report.md'}.")
    path, digest = current_candidate(row, run)
    final = bool(row.get("commit"))
    if final:
        path, digest = run / "verified", row["final_sha256"]
    check_snapshot(path, digest)
    if not (directory / "frozen").exists():
        shutil.copytree(path, directory / "frozen")
    check_snapshot(directory / "frozen", digest)
    return dict(
        sha256=digest,
        final=final,
        state=row["state"],
        outcome=row["outcome"],
        model=row.get("worker"),
        controller=row["binding"]["controller"],
        commit=row.get("commit"),
    )


def replay(source, root):
    load_env(ROOT / ".env")
    os.environ.update(
        GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"
    )
    os.environ.pop("GITHUB_TOKEN", None)
    root = safe_run_dir(root, source)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    manifest = json.loads((PROJECT / "benchmark.json").read_bytes())
    with lock(root / "lock"):
        binding = {
            name: sha((PROJECT / name).read_bytes())
            for name in ("benchmark.json", "brief.md", "public-interface.md")
        }
        if (root / "inputs.json").exists() and json.loads(
            (root / "inputs.json").read_bytes()
        ) != binding:
            raise ValueError("Changed experiment inputs.")
        artifact(root / "inputs.json", encode(binding))
        controls(source, root, manifest)
        seal = root / "both-frozen.json"
        if not seal.exists():
            arms = {label: arm(root, label) for label in "AB"}
            if any(arms["A"][key] != arms["B"][key] for key in ("model", "controller")):
                raise ValueError("Conditions differ in model or controller.")
            artifact(seal, encode(arms))
        arms = json.loads(seal.read_bytes())
        if set(arms) != {"A", "B"}:
            raise ValueError("Both arms must be frozen before scoring.")
        for label in "AB":
            check_snapshot(root / label / "frozen", arms[label]["sha256"])
        for label in "AB":
            if arms[label]["final"]:
                score(
                    root,
                    label,
                    root / label / "frozen",
                    arms[label]["sha256"],
                    root / "held-out",
                    manifest,
                )
            else:
                print(f"{label} blocked without a release. No final score.")
    print("Evidence", root)
    return 0
