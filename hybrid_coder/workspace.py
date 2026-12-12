"""Pinned exports and byte-preserving edits in disposable snapshots."""

from bisect import bisect_left
import difflib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
import time

from .project001 import BASE, EXPORT_PATHS, sha, unique_keys


class ScopeError(ValueError):
    pass


class UnchangedEdit(ValueError):
    """All anchors were valid, but the proposal left the source unchanged."""


class InvalidAnchor(ValueError):
    """A before string did not identify a unique span in the source."""

    def __init__(self, path, index, reason):
        # The frozen evaluation uses the original diagnostic.
        super().__init__(f"Edit anchor must match exactly once: {path}")
        self.detail = f"{self} (anchor {index}, {reason})."


def export_base(source_repo, destination, timeout):
    export_tree(source_repo, BASE, destination, timeout, EXPORT_PATHS)


def export_tree(source_repo, commit, destination, timeout, paths=()):
    git = ["git", "--no-replace-objects", "-C", str(source_repo)]
    env = {"PATH": os.defpath, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_ALLOW_PROTOCOL": "", "GIT_NO_LAZY_FETCH": "1", "LC_ALL": "C"}
    deadline = time.monotonic() + timeout

    def read_git(*args, data=None):
        result = subprocess.run([*git, *args], input=data, env=env, capture_output=True,
                                timeout=max(0, deadline - time.monotonic()))
        if result.returncode:
            raise ValueError(f"Could not export pinned commit {commit} from {source_repo}. "
                             + result.stderr[-1000:].decode(errors="replace").strip())
        return result.stdout

    listing = read_git("ls-tree", "-r", "-z", "--full-tree", commit, "--", *paths)
    files = []
    for entry in listing.split(b"\0")[:-1]:
        metadata, name = entry.split(b"\t", 1)
        mode, kind, object_id = metadata.split()
        path = PurePosixPath(name.decode())
        if (kind != b"blob" or mode not in (b"100644", b"100755") or path.is_absolute()
                or any(part.casefold() in ("..", ".git") for part in path.parts)):
            raise ValueError(f"Unsupported pinned source entry: {path}")
        files.append((path, int(mode, 8) & 0o777, object_id))

    blobs = io.BytesIO(read_git("cat-file", "--batch", data=b"".join(oid + b"\n" for _, _, oid in files)))
    with tempfile.TemporaryDirectory(prefix="export-", dir=destination.parent) as tmp:
        staging = Path(tmp) / "tree"
        staging.mkdir()
        for path, mode, expected in files:
            object_id, kind, size = blobs.readline().split()
            data = blobs.read(int(size))
            if object_id != expected or kind != b"blob" or len(data) != int(size) or blobs.read(1) != b"\n":
                raise ValueError(f"Incomplete pinned source blob: {path}")
            target = staging / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(data)
            target.chmod(mode)
        publish(staging, destination)


def snapshot(root):
    if not stat.S_ISDIR(root.lstat().st_mode):
        raise ValueError(f"Snapshot root must be a directory: {root}")
    entries = {}
    for path in sorted(root.rglob("*")):
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            digest = None
        elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
            digest = sha(path.read_bytes())
        else:
            raise ValueError(f"Unsupported snapshot entry: {path.relative_to(root)}")
        entries[path.relative_to(root).as_posix()] = (info.st_mode, digest)
    return entries


def tree_hash(entries):
    return sha(json.dumps(entries, sort_keys=True).encode())


def publish(staging, destination):
    if destination.exists() or destination.is_symlink():
        if snapshot(staging) != snapshot(destination):
            raise ValueError(f"Existing snapshot differs from the expected tree: {destination}")
    else:
        staging.rename(destination)


def unwrap_json(raw):
    """Recognize only a single whole-message fence. Keep the original byte limit."""
    if len(raw) <= 65536:
        match = re.fullmatch(rb"```(?:json)?[ \t]*\r?\n(.*?)\r?\n[ \t]*```", raw.strip(), re.I | re.S)
        if match:
            return match[1]
    return raw


def decode_response(raw, allowed, create_paths=(), *, milestone=False):
    if len(raw) > 65536:
        raise ValueError("Worker response exceeds 65536 bytes.")
    try:
        reply = json.loads(raw.decode(), object_pairs_hook=unique_keys)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Malformed worker JSON.") from exc
    if not isinstance(reply, dict):
        raise ValueError("Expected a worker response object.")
    if reply.get("kind") == "blocked" and reply.keys() == {"kind", "reason", "question"}:
        for key in ("reason", "question"):
            if not isinstance(reply[key], str) or not reply[key].strip() or len(reply[key]) > 1000:
                raise ValueError(f"Invalid blocker {key}.")
            reply[key].encode()
        return reply
    fields = {"kind", "edits"}
    if milestone:
        fields.update(reply.keys() & {"documentation", "confusion"})
    if (reply.get("kind") != "edit" or reply.keys() != fields
            or not isinstance(reply["edits"], list) or not reply["edits"]):
        raise ValueError("Expected a nonempty edit list or a blocker.")
    for edit in reply["edits"]:
        if not isinstance(edit, dict) or not all(isinstance(value, str) for value in edit.values()):
            raise ValueError("Invalid edit fields.")
        if edit.keys() == {"op", "path", "content"} and edit["op"] == "create" and create_paths:
            scope = create_paths
        elif edit.keys() == {"path", "before", "after"}:
            scope = allowed
        else:
            raise ValueError("Invalid edit fields.")
        if edit["path"] not in scope:
            raise ScopeError(f"Edit outside the write allowlist: {edit['path']!r}")
    if milestone:
        for field in ("documentation", "confusion"):
            if field == "confusion" and field not in reply:
                continue
            value = reply.get(field)
            if not isinstance(value, str) or not value.strip() or len(value) > 1200:
                raise ValueError(f"Include a nonempty top-level {field} string of at most 1200 characters.")
            value.encode()
    return reply


def replace_spans(original, edits):
    crlf = [match.start() - index for index, match in enumerate(re.finditer(rb"\r\n", original))]
    normalized = original.replace(b"\r\n", b"\n")
    spans = []
    for index, edit in enumerate(edits, 1):
        before = edit["before"].encode().replace(b"\r\n", b"\n")
        after = edit["after"].encode().replace(b"\r\n", b"\n")
        start = normalized.find(before)
        if not before or start < 0 or normalized.find(before, start + 1) >= 0:
            reason = "empty" if not before else "no match" if start < 0 else "multiple matches"
            raise InvalidAnchor(edit["path"], index, reason)
        end = start + len(before)
        first_break = normalized.find(b"\n", start)
        if first_break == -1:
            first_break = normalized.rfind(b"\n", 0, start)
        ending = b"\r\n" if first_break in crlf else b"\n"
        left, right = start + bisect_left(crlf, start), end + bisect_left(crlf, end)
        spans.append((left, right, original[left:right] if before == after else after.replace(b"\n", ending)))
    parts = []
    cursor = 0
    for start, end, replacement in sorted(spans):
        if start < cursor:
            raise ValueError("Edit anchors overlap.")
        parts.extend((original[cursor:start], replacement))
        cursor = end
    return b"".join([*parts, original[cursor:]])


def apply_edits(base, base_entries, candidate, edits, *, validate=None):
    by_path = {}
    for edit in edits:
        by_path.setdefault(edit["path"], []).append(edit)
    replacements = {}
    created = set()
    for path, changes in by_path.items():
        if any(edit.get("op") == "create" for edit in changes):
            if len(changes) != 1 or path in base_entries or not changes[0]["content"].strip():
                raise ValueError(f"Create requires one nonempty file at an absent path: {path}")
            created.add(path)
            replacements[path] = changes[0]["content"].encode()
        else:
            if path not in base_entries:
                raise ValueError(f"Edit requires an existing file: {path}")
            original = (base / path).read_bytes()
            revised = replace_spans(original, changes)
            if revised != original:
                replacements[path] = revised
    if not replacements:
        raise UnchangedEdit("Candidate diff must contain only approved file content changes.")
    if validate:
        for path, data in replacements.items():
            validate(path, data)
    with tempfile.TemporaryDirectory(prefix="candidate-", dir=candidate.parent) as tmp:
        staging = Path(tmp) / "tree"
        shutil.copytree(base, staging)
        for path, data in replacements.items():
            target = staging / path
            if path in created:
                target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            if path in created:
                target.chmod(0o644)
        entries = snapshot(staging)
        parents = {parent.as_posix() for path in created for parent in PurePosixPath(path).parents
                   if parent != PurePosixPath(".")}
        changed = {path for path in base_entries if base_entries[path] != entries.get(path)}
        if (not (changed or created) or not changed <= replacements.keys()
                or base_entries.keys() | created | parents != entries.keys()
                or any(base_entries[path][0] != entries[path][0] for path in changed)):
            raise ValueError("Candidate diff must contain only approved file content changes.")
        publish(staging, candidate)
    return tree_hash(entries)


def candidate_diff(base, candidate, paths):
    chunks = []
    for path in paths:
        source, target = base / path, candidate / path
        if not target.is_file():
            continue
        before = source.read_bytes().splitlines(keepends=True) if source.is_file() else []
        after = target.read_bytes().splitlines(keepends=True)
        diff = difflib.diff_bytes(difflib.unified_diff, before, after,
                                  f"a/{path}".encode() if source.is_file() else b"/dev/null", f"b/{path}".encode())
        for line in diff:
            chunks.append(line if line.endswith(b"\n") else line + b"\n\\ No newline at end of file\n")
    return b"".join(chunks)
