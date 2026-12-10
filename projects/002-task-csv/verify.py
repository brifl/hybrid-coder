"""Independent acceptance for the task-list CSV exporter inside the M2 sandbox."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


CASES = (
    ("populated", '[{"title":"Read","completed":true},{"title":"Write","completed":false}]',
     "title,completed\nRead,true\nWrite,false\n"),
    ("empty", "[]", "title,completed\n"),
    ("quoted-title", '[{"title":"Edit, then say \\"done\\"","completed":false}]',
     'title,completed\n"Edit, then say ""done""",false\n'),
    ("invalid-input", '[{"title":"Read","completed":"yes"}]', None),
)
API = """import json, sys
from exporter import export_tasks
try:
    result = export_tasks(json.load(sys.stdin))
except ValueError:
    sys.exit(2)
sys.stdout.write(result)
"""


def execute(args, data=None):
    return subprocess.run([sys.executable, "-B", *args], input=data, capture_output=True, timeout=8)


def exercise(phase, case, data, expected, scratch):
    path = scratch / "tasks.json"
    path.write_text(data, encoding="utf-8")
    proc = execute(["-c", API], data.encode()) if phase == "exporter" else execute(["export_tasks.py", str(path)])
    if expected is None:
        valid = proc.returncode == 2 and proc.stdout == b"" and (phase == "exporter" or bool(proc.stderr.strip()))
        expectation = "exit 2 and empty stdout, with a diagnostic from the CLI"
    else:
        valid = proc.returncode == 0 and proc.stdout == expected.encode() and proc.stderr == b""
        expectation = repr(expected) + " on stdout and exit 0"
    if valid:
        return None, proc.stdout.decode()
    failure = {"case": case, "expected": expectation,
               "observed": f"exit {proc.returncode}, stdout {proc.stdout[:180]!r}, stderr {proc.stderr[-250:]!r}"}
    return failure, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("exporter", "cli", "tests"))
    phase = parser.parse_args().phase
    failures = []
    sample = None
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        for case, data, expected in CASES:
            failure, output = exercise(phase, case, data, expected, scratch)
            if failure:
                failures.append(failure)
            elif case == "quoted-title" and phase != "exporter":
                sample = {"input": data, "output": output}
        if phase == "tests":
            proc = execute(["-m", "unittest", "discover", "-p", "test_exporter.py", "-v"])
            match = re.search(rb"(?m)^Ran (\d+) tests? in ", proc.stderr)
            if proc.returncode != 0 or not match or int(match[1]) < 3:
                failures.append({"case": "worker-tests", "expected": "At least three passing unittest tests",
                                 "observed": f"exit {proc.returncode}, {proc.stderr[-420:]!r}"})
    count = 5 if phase == "tests" else 4
    print(json.dumps({"group": phase, "ran": count, "failed": len(failures), "invalid": 0,
                      "failures": failures, "sample": sample}))
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
