"""Local package review for the separately reviewed Website successor."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/devstack"))
from current_packages import check_common

PINS = {
    "staff": "49923d45257ab102d89b7ab21c4ce9057bbee61334e724280e3f026502808a69",
    "reg": "db7d1a9f0000a0d2a0e8c037b07ec2dd55ac14f12858c62e107cf40d167be856",
    "prior_staff": "6d81f43d742adba5e2be0f1b81be92aefc3da5a3e93061abc143dfb9dbd8f098",
    "prior_reg": "6f5046944b8f0b03282319618c74092c641c57fd52c471688fd85f05eb46d862",
    "prior_website": "c46fb71e4140b238cca8d645e930e48f0e522c64451f3c23c7a1c10245429afa",
}

def run(paths):
    for key, expected in PINS.items():
        p=paths[key].absolute()
        if p.resolve(strict=True)!=p or not p.is_file() or sha256(p.read_bytes()).hexdigest()!=expected:
            raise ValueError("Exact package input mismatch")

    class CandidateReview(unittest.TestCase):
        def test_approved_current_pair_passes_unchanged_common_review(self):
            check_common(paths["staff"],paths["reg"])

        def test_previous_pair_is_not_mistaken_for_current_pair(self):
            with self.assertRaisesRegex(ValueError,"^Common-runtime provider artifact differs from reviewed pin$"):
                check_common(paths["prior_staff"],paths["prior_reg"])

        def test_only_reviewed_identity_fields_changed(self):
            with ZipFile(paths["prior_website"]) as prior:
                old=json.loads(prior.read("website/integration/common-runtime-pin.json"))
                current=json.loads((ROOT/"src/website/integration/common-runtime-pin.json").read_text())
                expected={
                    "LFC-Staff-System": ("0.1.0-dev.39", "4d14227868c411d67a4b919dd96a0bb06c2449a3", PINS["staff"]),
                    "LFC-Reg-System": ("0.1.0-dev.35", "2bf62f13818733ca67d9f4f4d139f1aa5f17ada0", PINS["reg"]),
                }
                for key,(version,commit,digest) in expected.items():
                    old[key].update(version=version,source_commit=commit,artifact_sha256=digest)
                self.assertEqual(current,old)

    return unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(CandidateReview)).wasSuccessful()

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in PINS:
        parser.add_argument("--"+name.replace("_","-"),required=True,type=Path)
    raise SystemExit(0 if run(vars(parser.parse_args())) else 1)
