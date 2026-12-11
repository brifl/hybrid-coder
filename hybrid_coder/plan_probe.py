"""Launch the approved Python CLI in the candidate sandbox."""

import os
import sys


if __name__ == "__main__":
    os.execv(sys.executable, [sys.executable, "-B", "/target/" + sys.argv[1], *sys.argv[2:]])
