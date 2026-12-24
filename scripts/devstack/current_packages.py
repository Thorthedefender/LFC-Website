"""Verify the exact, independently built common-runtime development cohort."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json

PINS = Path(__file__).resolve().parents[2] / "src/website/integration"


def _digest(data):
    return sha256(data).hexdigest()


def _same_contract(archive, name, local, checksum):
    payload = archive.read(name)
    if _digest(payload) != checksum or (local is not None and payload != (PINS / local).read_bytes()):
        raise ValueError("Provider contract differs from reviewed pin")


def _verify_console_subset(upstream, local):
    """Website retains the exact reviewed 1.1 command scope; HR additions stay native-only."""
    if upstream.get("version") != "1.6.0" or local.get("version") != "1.1.0":
        raise ValueError("Unreviewed console version")
    expected = {
        "hr-personnel-label": ["membership_id", "revision", "display_name"],
        "hr-roster": [],
        "hr-shift-review": ["request_id", "review", "approve"],
        "hr-identity-roster": [],
        "hr-invite-request": ["subject","display_name","role","expires"],
        "hr-invite-approve": ["request_id","review"],
        "hr-invite-issue": ["request_id","review"],
        "hr-offboard": ["membership_id","review"],
        "hr-attendance-roster": ["shift_id"],
        "hr-attendance-transition": ["shift_id","membership_id","review","target"],
        "hr-role-roster": [],
        "hr-role-preview": ["membership_id", "role"],
        "hr-role-request": ["membership_id", "role", "review"],
        "hr-role-review": ["request_id"],
        "hr-role-approve": ["request_id", "review"],
        "hr-role-commit": ["request_id", "review"],
        "hr-department-roster": [],
        "hr-department-preview": ["membership_id", "department_id"],
        "hr-department-confirm": ["membership_id", "department_id", "review"],
    }
    projected = dict(upstream)
    commands = dict(projected["commands"])
    for name, fields in expected.items():
        if commands.pop(name, None) != fields:
            raise ValueError("Unreviewed console HR extension")
    projected["commands"] = commands
    projected["version"] = "1.1.0"
    if projected != local:
        raise ValueError("Existing Website console contract changed")


def check_common(staff, reg):
    pins = json.loads((PINS / "common-runtime-pin.json").read_text())
    sp, rp = pins["LFC-Staff-System"], pins["LFC-Reg-System"]
    for package, pin in ((staff, sp), (reg, rp)):
        if _digest(package.read_bytes()) != pin["artifact_sha256"]:
            raise ValueError("Common-runtime provider artifact differs from reviewed pin")
    with ZipFile(staff) as s, ZipFile(reg) as r:
        for archive, path in ((s, "staff_system"), (r, "reg_system")):
            fp = json.loads(archive.read(path + "/foundation-pin.json"))
            if any(fp[k] != v for k, v in pins["foundation"].items()):
                raise ValueError("Provider Foundation runtime differs")
        _same_contract(s, "staff_system/console/console-v1.json", None, sp["contract_sha256"])
        _same_contract(s, "staff_system/identity/browser-local-credentials-v1.json", "staff-browser-local-credentials-v1.json", sp["browser_contract_sha256"])
        _same_contract(s,"staff_system/identity/local-recovery-v1.json","staff-local-recovery-v1.json",sp["recovery_contract_sha256"])
        _verify_console_subset(json.loads(s.read("staff_system/console/console-v1.json")),
                               json.loads((PINS / "staff-console-v1.json").read_text()))
        operations = json.loads((PINS / "staff-operations-pin.json").read_text())["contracts"]
        for local, name in (("staff-logistics-v1.json", "staff_system/logistics/logistics-v1.json"),
                            ("staff-public-program-v1.json", "staff_system/program/public-program-v1.json")):
            _same_contract(s, name, local, operations[local])
        for local, name in (("reg-registration-v1.json", "reg_system/webapi/registration-v1.json"),
                            ("reg-portal-v1.json", "reg_system/portal/portal-v1.json")):
            _same_contract(r, name, local, rp["contracts"][local])
        for pin_path, name in (("staff_system/integration/reg-privacy-pin.json", "reg_system/desk/desk-v1.json"),
                               ("staff_system/offline/reg-offline-pin.json", "reg_system/offline/offline-v1.json")):
            _same_contract(r, name, None, json.loads(s.read(pin_path))["contract_sha256"])
        _same_contract(r,"reg_system/identity/local-credentials-v1.json","reg-local-credentials-v1.json",rp["contracts"]["reg-local-credentials-v1.json"])
        _same_contract(r,"reg_system/identity/local-recovery-v1.json","reg-local-recovery-v1.json",rp["contracts"]["reg-local-recovery-v1.json"])
        ref = json.loads(r.read("reg_system/integration/staff-provider-pin.json"))
        if ref["artifact_sha256"] != sp["artifact_sha256"]:
            raise ValueError("Registration Staff reference pin differs")
