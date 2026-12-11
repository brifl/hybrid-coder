"""Independent mixed-key regression for the preserved CSV candidate."""

import json
import subprocess
import sys


PROBE = """from exporter import export_tasks
try:
    export_tasks([{'title': 'Write', 'completed': False, 1: True, 'extra': True}])
except Exception as exc:
    print(type(exc).__name__)
else:
    print('no exception')
"""


def main():
    proc = subprocess.run([sys.executable, "-B", "-c", PROBE], capture_output=True, timeout=8)
    passed = proc.returncode == 0 and proc.stdout == b"ValueError\n" and not proc.stderr
    failures = [] if passed else [{
        "case": "mixed-key-invalid-row", "expected": "ValueError for a row with extra keys 1 and 'extra'",
        "observed": proc.stdout.decode(errors="replace").strip()[:160] or f"exit {proc.returncode}",
    }]
    print(json.dumps({"group": "mixed-keys", "ran": 1, "failed": len(failures), "invalid": 0,
                      "failures": failures}))
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
