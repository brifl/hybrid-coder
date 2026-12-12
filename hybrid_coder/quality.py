"""Controller-owned release formatting. Tools receive source on stdin, never target configuration."""

from functools import lru_cache
import os
from pathlib import Path
import re
import shutil
import subprocess

from .live_worker import WorkerError


RUFF_VERSION = "0.14.10"
TEXT_SUFFIXES = {
    ".py",
    ".pyi",
    ".md",
    ".txt",
    ".rst",
    ".json",
    ".jsonl",
    ".toml",
    ".ini",
    ".yaml",
    ".yml",
    ".html",
    ".css",
    ".js",
    ".ts",
    ".jsx",
    ".tsx",
    ".sql",
    ".sh",
}


class QualityError(ValueError):
    """A source problem that the worker can repair."""


def _run(executable, *args, data=b""):
    try:
        return subprocess.run(
            [executable, *args],
            input=data,
            capture_output=True,
            cwd="/",
            env={"LC_ALL": "C.UTF-8", "RAYON_NUM_THREADS": "1"},
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise WorkerError(
            f"Ruff is unavailable. Install with pipx install ruff=={RUFF_VERSION}."
        ) from error


@lru_cache(maxsize=1)
def check_tool():
    # Prefer a private pin so users can keep another Ruff for their own projects.
    home = Path.home()
    private = home / ".local/share/hybrid-coder" / f"ruff-{RUFF_VERSION}/bin/ruff"
    path = os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p))
    for executable in (private, shutil.which("ruff", path=path), home / ".local/bin/ruff"):
        if executable and os.access(executable, os.X_OK):
            result = _run(executable, "--version")
            if result.returncode == 0 and result.stdout.strip() == f"ruff {RUFF_VERSION}".encode():
                return Path(executable)
    raise WorkerError(
        f"Expected Ruff {RUFF_VERSION}. Install with pipx install ruff=={RUFF_VERSION} "
        "or use the private installation in docs/quickstart.md."
    )


def ruff(*args, data=b""):
    return _run(check_tool(), *args, data=data)


def clean_text(path, data, *, fixes=None):
    suffix = Path(path).suffix.lower()
    python = suffix in (".py", ".pyi")
    if suffix not in TEXT_SUFFIXES or (not python and b"\0" in data):
        return data
    if b"\0" in data:
        raise QualityError(f"{path} contains a null byte in Python source.")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise QualityError(f"{path} must contain UTF-8 text.") from error
    clean = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if clean and not clean.endswith(b"\n"):
        clean += b"\n"
    if not python:
        return clean
    common = (
        "--isolated",
        "--no-cache",
        "--target-version",
        "py311",
        "--line-length",
        "100",
        "--stdin-filename",
        "worker" + suffix,
        "-",
    )
    # A bare filename keeps Ruff isolated from the target's project and configuration.
    fixed = ruff("check", "--fix-only", "--show-fixes", "--no-unsafe-fixes", *common, data=clean)
    if fixed.returncode:
        raise QualityError(f"{path} · Ruff could not apply safe fixes.")
    if fixes is not None and fixed.stdout != clean:
        # Keep rule IDs only. Ruff output may quote project source.
        fixes[path] = sorted(
            set(re.findall(r"\b[A-Z]+[0-9]+\b", fixed.stderr.decode(errors="replace")))
        )
    formatted = ruff("format", *common, data=fixed.stdout)
    if formatted.returncode:
        detail = formatted.stderr.decode(errors="replace").splitlines()
        raise QualityError(f"{path} · Ruff format · {detail[0][:240] if detail else 'parse error'}")
    checked = ruff("check", "--output-format", "concise", *common, data=formatted.stdout)
    if checked.returncode:
        detail = checked.stdout.decode(errors="replace").splitlines()
        raise QualityError(f"{path} · Ruff lint · {detail[0][:240] if detail else 'check failed'}")
    return formatted.stdout
