"""Launch the approved Python CLI in the candidate sandbox."""

import os
import sys


if __name__ == "__main__":
    if sys.argv[1:] == ["--preflight"]:
        print("sandbox ready")
        raise SystemExit
    os.execv(sys.executable, [sys.executable, "-B", "/target/" + sys.argv[1], *sys.argv[2:]])
