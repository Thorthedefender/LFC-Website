"""Fail closed on modified or mixed provider artifacts before importing providers."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from copy import deepcopy
from zipfile import ZipFile
import json
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from devstack.current_packages import check_common, _verify_console_subset, PINS


def run(staff, reg):
    check_common(staff, reg)
    with ZipFile(staff) as archive:
        upstream = json.loads(archive.read("staff_system/console/console-v1.json"))
    local = json.loads((PINS / "staff-console-v1.json").read_text())
    _verify_console_subset(upstream, local)
    assert not {"hr-personnel-label", "hr-roster", "hr-shift-review", "hr-identity-roster", "hr-invite-request", "hr-invite-approve", "hr-invite-issue", "hr-offboard", "hr-attendance-roster", "hr-attendance-transition", "hr-department-roster", "hr-department-preview", "hr-department-confirm","hr-role-roster","hr-role-preview","hr-role-request","hr-role-review","hr-role-approve","hr-role-commit"} & local["commands"].keys()
    for change in ("unreviewed", "changed", "missing", "missing-department", "changed-department", "missing-role", "changed-role"):
        modified = deepcopy(upstream)
        if change == "unreviewed":
            modified["commands"]["unreviewed"] = []
        elif change == "changed":
            modified["commands"]["finance"] = ["unexpected"]
        elif change == "missing":
            modified["commands"].pop("hr-identity-roster")
        elif change == "missing-department":
            modified["commands"].pop("hr-department-roster")
        elif change == "changed-department":
            modified["commands"]["hr-department-confirm"].append("role")
        elif change == "missing-role":
            modified["commands"].pop("hr-role-roster")
        else:
            modified["commands"]["hr-role-commit"].append("role")
        with TestCase().assertRaises(ValueError):
            _verify_console_subset(modified, local)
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
