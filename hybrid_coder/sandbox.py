"""Disposable, resource-bounded check processes with no network or controller secrets."""

import os
from pathlib import Path
import signal
import subprocess
import tempfile


PYTHON = "/usr/bin/python3"


def sandbox_command(target, verifier, args, hide_plan=False):
    for name in ("bwrap", "prlimit"):
        if not Path("/usr/bin", name).is_file():
            raise ValueError(f"Install {name} in Linux/WSL before running M2.")
    mounts = []
    for runtime in ("/usr", "/lib", "/lib64", "/bin"):
        if Path(runtime).exists():
            mounts.extend(("--ro-bind", runtime, runtime))
    return ["/usr/bin/prlimit", "--as=536870912", "--cpu=30", "--nproc=128", "--nofile=64", "--fsize=1048576",
            "--", "/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--unshare-net", "--disable-userns", "--die-with-parent",
            "--cap-drop", "ALL", "--clearenv",
            *mounts, "--dev", "/dev", "--size", "16777216", "--tmpfs", "/tmp", "--ro-bind", str(target), "/target",
            *(["--tmpfs", "/target/.hybrid", "--remount-ro", "/target/.hybrid"] if hide_plan else []),
            "--ro-bind", str(verifier), "/verify.py", "--chdir", "/target",
            "--setenv", "HOME", "/tmp", "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "PYTHONUTF8", "1", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
            PYTHON, "-I", "-B", "/verify.py", *args]


def run_isolated(target, verifier, args, timeout, *, input_data=None, hide_plan=False):
    command = sandbox_command(target, verifier, args, hide_plan)
    with tempfile.TemporaryFile() as stdin, tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        if input_data is not None:
            stdin.write(input_data)
            stdin.seek(0)
        proc = subprocess.Popen(command, stdin=stdin, stdout=stdout, stderr=stderr,
                                env={}, start_new_session=True)
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None, b"", "Isolated verifier exceeded its wall time."
        finally:
            if proc.returncode is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
        output = os.pread(stdout.fileno(), 16385, 0)
        offset = 0 if hide_plan else max(0, stderr.tell() - 6000)
        diagnostic = os.pread(stderr.fileno(), 16384 if hide_plan else 6000, offset).decode(errors="replace")
        if len(output) > 16384 or (hide_plan and stderr.tell() > 16384):
            return 2, b"", "Isolated verifier exceeded its output limit."
        return proc.returncode, output, diagnostic
