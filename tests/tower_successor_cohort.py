"""Read-only comparison of the proposed unsigned Staff39/Reg35/Website40 cohort."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/devstack"))
from current_packages import check_common, _verify_console_subset

PINS = {
    "staff": "49923d45257ab102d89b7ab21c4ce9057bbee61334e724280e3f026502808a69",
    "reg": "db7d1a9f0000a0d2a0e8c037b07ec2dd55ac14f12858c62e107cf40d167be856",
    "website": "c46fb71e4140b238cca8d645e930e48f0e522c64451f3c23c7a1c10245429afa",
}

def digest(raw):
    return sha256(raw).hexdigest()

def run(paths):
    for key, expected in PINS.items():
        path = paths[key].absolute()
        if path.resolve(strict=True) != path or not path.is_file() or digest(path.read_bytes()) != expected:
            raise ValueError("Exact package input mismatch")

    class SuccessorReview(unittest.TestCase):
        def test_contract_bytes_and_existing_consumer_copies(self):
            with ZipFile(paths["website"]) as w, ZipFile(paths["staff"]) as s, ZipFile(paths["reg"]) as r:
                prefix = "website/integration/"
                pins = json.loads(w.read(prefix + "common-runtime-pin.json"))
                sp, rp = pins["LFC-Staff-System"], pins["LFC-Reg-System"]
                ops = json.loads(w.read(prefix + "staff-operations-pin.json"))["contracts"]
                rows = [(s,"staff_system/console/console-v1.json",None,sp["contract_sha256"]),
                        (s,"staff_system/identity/browser-local-credentials-v1.json","staff-browser-local-credentials-v1.json",sp["browser_contract_sha256"]),
                        (s,"staff_system/identity/local-recovery-v1.json","staff-local-recovery-v1.json",sp["recovery_contract_sha256"])]
                for name, member in (("staff-logistics-v1.json","staff_system/logistics/logistics-v1.json"),
                                     ("staff-public-program-v1.json","staff_system/program/public-program-v1.json")):
                    rows.append((s,member,name,ops[name]))
                for name, member in (("reg-registration-v1.json","reg_system/webapi/registration-v1.json"),
                                     ("reg-portal-v1.json","reg_system/portal/portal-v1.json"),
                                     ("reg-local-credentials-v1.json","reg_system/identity/local-credentials-v1.json"),
                                     ("reg-local-recovery-v1.json","reg_system/identity/local-recovery-v1.json")):
                    rows.append((r,member,name,rp["contracts"][name]))
                for pin_name,member in (("staff_system/integration/reg-privacy-pin.json","reg_system/desk/desk-v1.json"),
                                        ("staff_system/offline/reg-offline-pin.json","reg_system/offline/offline-v1.json")):
                    rows.append((r,member,None,json.loads(s.read(pin_name))["contract_sha256"]))
                self.assertEqual(len(rows),11)
                for archive,member,local,expected in rows:
                    with self.subTest(contract=member):
                        raw=archive.read(member)
                        self.assertEqual(digest(raw),expected)
                        if local is not None:
                            self.assertEqual(raw,w.read(prefix+local))
                            self.assertEqual(raw,(ROOT/"src"/prefix/local).read_bytes())
                _verify_console_subset(json.loads(s.read("staff_system/console/console-v1.json")),
                                       json.loads(w.read(prefix+"staff-console-v1.json")))

        def test_foundation_and_registration_reference_metadata(self):
            with ZipFile(paths["website"]) as w, ZipFile(paths["staff"]) as s, ZipFile(paths["reg"]) as r:
                pins=json.loads(w.read("website/integration/common-runtime-pin.json"))
                for archive,component in ((s,"staff_system"),(r,"reg_system")):
                    fp=json.loads(archive.read(component+"/foundation-pin.json"))
                    self.assertTrue(all(fp[k]==v for k,v in pins["foundation"].items()))
                ref=json.loads(r.read("reg_system/integration/staff-provider-pin.json"))
                self.assertEqual(ref["artifact_sha256"],PINS["staff"])
                self.assertEqual(ref["artifact_version"],"0.1.0-dev.39")
                self.assertEqual(ref["contract_sha256"],digest(s.read("staff_system/integration/event-reference-v1.json")))
                self.assertEqual(s.read("staff_system/integration/event-reference-v1.json"),
                                 r.read("reg_system/integration/event-reference-v1.json"))

        def test_existing_package_identity_gate_still_holds_new_pair(self):
            with self.assertRaisesRegex(ValueError,"^Common-runtime provider artifact differs from reviewed pin$"):
                check_common(paths["staff"],paths["reg"])

    return unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(SuccessorReview)).wasSuccessful()

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in PINS:
        parser.add_argument("--"+name,required=True,type=Path)
    raise SystemExit(0 if run(vars(parser.parse_args())) else 1)
