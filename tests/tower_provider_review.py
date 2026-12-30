"""Review-only compatibility witness for exact old/new Staff and Reg packages."""
import argparse
import json
from hashlib import sha256
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/devstack"))
from current_packages import check_common, _verify_console_subset

PINS = {
    "prior_staff": "6d81f43d742adba5e2be0f1b81be92aefc3da5a3e93061abc143dfb9dbd8f098",
    "prior_reg": "6f5046944b8f0b03282319618c74092c641c57fd52c471688fd85f05eb46d862",
    "candidate_staff": "49923d45257ab102d89b7ab21c4ce9057bbee61334e724280e3f026502808a69",
    "candidate_reg": "aa715e3443a95c11d89df25fedf9283ea360c1995aaa6073dcd6e743bee23b15",
    "candidate_website": "c46fb71e4140b238cca8d645e930e48f0e522c64451f3c23c7a1c10245429afa",
}


def run(paths):
    for key, pin in PINS.items():
        p = paths[key].absolute()
        if p.resolve(strict=True) != p or not p.is_file() or sha256(p.read_bytes()).hexdigest() != pin:
            raise ValueError("Exact package input mismatch")
    class ProviderReview(unittest.TestCase):
        def test_previous_exact_pair_still_passes(self):
            check_common(paths["prior_staff"], paths["prior_reg"])

        def test_successor_pair_still_requires_new_review(self):
            with self.assertRaisesRegex(ValueError, "^Common-runtime provider artifact differs from reviewed pin$"):
                check_common(paths["candidate_staff"], paths["candidate_reg"])

        def test_packaged_console_subset_is_intentional(self):
            with ZipFile(paths["candidate_staff"]) as staff, ZipFile(paths["candidate_website"]) as website:
                upstream = json.loads(staff.read("staff_system/console/console-v1.json"))
                local_raw = website.read("website/integration/staff-console-v1.json")
                local = json.loads(local_raw)
                self.assertEqual(local_raw, (ROOT / "src/website/integration/staff-console-v1.json").read_bytes())
                self.assertEqual(len(local["commands"]), 32)
                self.assertEqual(len(upstream["commands"]), 51)
                # Existing approved subset comparator, not an authorization or mutation.
                _verify_console_subset(upstream, local)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ProviderReview)
    return unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in PINS:
        parser.add_argument("--" + name.replace("_", "-"), required=True, type=Path)
    raise SystemExit(0 if run(vars(parser.parse_args())) else 1)
