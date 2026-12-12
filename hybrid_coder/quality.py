"""Controller-owned release formatting. Tools receive source on stdin, never target configuration."""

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


def ruff(*args, data=b""):
    executable = shutil.which("ruff") or str(Path.home() / ".local/bin/ruff")
    try:
        return subprocess.run(
            [executable, *args],
            input=data,
            capture_output=True,
            env={"LC_ALL": "C.UTF-8", "RAYON_NUM_THREADS": "1"},
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise WorkerError(
            f"Ruff is unavailable. Install with pipx install ruff=={RUFF_VERSION}."
        ) from error


def check_tool():
    if ruff("--version").stdout.strip() != f"ruff {RUFF_VERSION}".encode():
        raise WorkerError(
            f"Expected Ruff {RUFF_VERSION}. Install with pipx install --force ruff=={RUFF_VERSION}."
        )


def clean_text(path, data, *, fixes=None):
    suffix = Path(path).suffix.lower()
    if suffix not in TEXT_SUFFIXES or b"\0" in data:
        return data
    data.decode("utf-8")
    clean = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if clean and not clean.endswith(b"\n"):
        clean += b"\n"
    if suffix not in (".py", ".pyi"):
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
