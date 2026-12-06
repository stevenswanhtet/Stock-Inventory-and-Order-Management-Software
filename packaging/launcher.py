"""PyInstaller entry point, shared by all the executables in the build.

EOSDashboard(.exe) starts the read-only dashboard app; the others start the main app
(or run an administrator command such as setup-live when given one).
"""
import sys
from pathlib import Path

from ecl_inventory.__main__ import main

if __name__ == "__main__":
    if "dashboard" in Path(sys.executable).stem.lower() and len(sys.argv) == 1:
        sys.exit(main(["dashboard"]))
    sys.exit(main())
