"""Execute the fixed verifier and distinguish complete results from invalid checks."""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

from .project001 import unique_keys
from .workspace import snapshot, tree_hash


def check_counts(check, expected, output, status):
    try:
        result = json.loads(output, object_pairs_hook=unique_keys)
        ran, failed, invalid = (result[key] for key in ("ran", "failed", "invalid"))
        if (result.keys() != {"group", "ran", "failed", "invalid"} or result["group"] != check
                or any(type(value) is not int for value in (ran, failed, invalid))
                or ran != expected or not 0 <= failed <= ran or invalid != 0
                or status != int(failed > 0)):
            raise ValueError("Incomplete or invalid check results.")
    except (KeyError, TypeError, ValueError, RecursionError):
        return {"status": "verifier_error", "exit_code": status}
    return {"status": "failed" if failed else "passed", "passed": ran - failed, "ran": ran,
            "exit_code": status}


def run_check(source, expected_tree, verifier, stage, check, count, timeout, lease):
    with tempfile.TemporaryDirectory(prefix="check-", dir=source.parent) as temporary:
        scratch = Path(temporary)
        target = scratch / "target"
        shutil.copytree(source, target)
        if tree_hash(snapshot(target)) != expected_tree:
            raise ValueError("Verification input differs from the recorded snapshot.")
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as diagnostic:
            proc = subprocess.Popen(
                [sys.executable, "-I", "-B", str(verifier), "--group", check],
                cwd=target, env={"PATH": os.defpath, "HOME": str(scratch), "TMPDIR": str(scratch), "LC_ALL": "C.UTF-8"},
                stdin=subprocess.DEVNULL, stdout=output, stderr=diagnostic,
                start_new_session=True, pass_fds=(lease,),
            )
            try:
                print(f"Checking {stage} {check}", flush=True)
                proc.wait(timeout=timeout)
                result = check_counts(check, count, os.pread(output.fileno(), 4096, 0), proc.returncode)
                if output.tell() > 4096:
                    result = {"status": "verifier_error", "exit_code": proc.returncode}
            except subprocess.TimeoutExpired:
                result = {"status": "timeout"}
            finally:
                if proc.returncode is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait()
            offset = max(0, diagnostic.tell() - 5000)
            result["diagnostic"] = os.pread(diagnostic.fileno(), 5000, offset).decode(errors="replace")
        if tree_hash(snapshot(target)) != expected_tree:
            result = {"status": "verifier_error", "detail": "Verifier changed its input tree."}
        return result
