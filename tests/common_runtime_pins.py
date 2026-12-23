"""Fail closed on modified or mixed provider artifacts before importing providers."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from devstack.current_packages import check_common


def run(staff, reg):
    check_common(staff, reg)
    with TemporaryDirectory() as root:
        tampered = Path(root) / "modified.pyz"
        for original, substitute in ((staff, lambda path: (path, reg)),
                                     (reg, lambda path: (staff, path))):
            tampered.write_bytes(original.read_bytes() + b"changed")
            with TestCase().assertRaises(ValueError):
                check_common(*substitute(tampered))
        with TestCase().assertRaises(ValueError):
            check_common(reg, staff)
    print("Common-runtime exact artifacts, provider contracts and modified/mixed artifact denial passed.")


if __name__ == "__main__":
    run(*(Path(x).resolve() for x in sys.argv[1:]))
