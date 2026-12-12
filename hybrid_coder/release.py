"""Build a new release snapshot without modifying worker attempts or test evidence."""

import html
from pathlib import Path
import shutil
import tempfile

from .m2 import check_snapshot
from .progress import plain
from .quality import QualityError, RUFF_VERSION, clean_text
from .workspace import publish, snapshot, tree_hash


def implementation_notes(plan, row):
    lines = [
        f"# Implemented behavior · {plan.milestone}",
        "",
        "After publication the frontier reviewer checks the result against the design and plans the next milestone.",
        "",
        f"Plan revision `{row['binding']['base']}`",
        "",
    ]
    for task in plan.tasks:
        attempt = next(
            a for a in reversed(row["attempts"]) if a["task"] == task.id and a["status"] == "passed"
        )
        lines.append(f"## {task.id}")
        lines.append("")
        if note := attempt.get("documentation"):
            # Render model prose as text, never HTML, images, headings or links.
            lines.append(plain(note, limit=1200))
        else:
            lines.append("Earlier run. See the verified checks and source for this task.")
        files = sorted(
            {
                path
                for earlier in row["attempts"]
                if earlier["task"] == task.id and earlier["status"] in ("passed", "failed")
                for path in earlier.get("files", [])
            }
        )
        if files:
            paths = ", ".join("<code>" + html.escape(path) + "</code>" for path in files)
            lines.extend(("", f"Files edited · {paths}"))
        checks = ", ".join(
            f"`{key}` ({r['passed']}/{r['ran']})" for key, r in attempt["checks"].items()
        )
        lines.extend(("", f"Task checks · {checks}", ""))
    return "\n".join(lines).encode()


def prepare_release(root, row, plan, candidate, digest):
    entries = check_snapshot(candidate, digest)
    base = check_snapshot(root / "base", row["base_sha256"])
    changed = [p for p in plan.write_paths if entries.get(p) != base.get(p)]
    if not changed:
        raise QualityError("The milestone produced no source changes.")
    release = root / "release"
    formatted = []
    fixes = {}
    with tempfile.TemporaryDirectory(prefix="release-", dir=root) as tmp:
        stage = Path(tmp) / "tree"
        shutil.copytree(candidate, stage)
        for path in changed:
            file = stage / path
            data = file.read_bytes()
            clean = clean_text(path, data, fixes=fixes)
            if data != clean:
                file.write_bytes(clean)
                formatted.append(path)
        cleaned = snapshot(stage)
        if all(cleaned.get(path) == base.get(path) for path in changed):
            raise QualityError(
                "Formatting left no implementation change. Review the plan before publishing notes."
            )
        notes = stage / plan.notes_path
        if notes.exists():
            raise ValueError(
                f"Implementation notes already exist at {plan.notes_path}. Use a new milestone ID."
            )
        notes.parent.mkdir(parents=True, exist_ok=True)
        with notes.open("xb") as output:
            output.write(implementation_notes(plan, row))
        notes.chmod(0o644)
        release_digest = tree_hash(snapshot(stage))
        publish(stage, release)
    row["release_source_sha256"] = digest
    row["quality"] = {
        "ruff": RUFF_VERSION,
        "formatted": formatted,
        "changed": changed,
        "safe_fixes": fixes,
    }
    row["notes"] = plan.notes_path
    return release, release_digest
