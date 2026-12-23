"""Actual browser workflow on the independently pinned common runtime."""
from pathlib import Path
import sys
from browser_stack import run
from devstack.current_packages import check_common

if __name__ == "__main__":
    run(*(Path(x).resolve() for x in sys.argv[1:]), package_check=check_common)
