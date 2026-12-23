"""Actual R14 Website browser interoperability with separately exact Staff22/Reg20.
The historical demo/default pin remains untouched; this is an explicit current-cohort
test with both exact artifact hashes and unchanged consumed legacy contracts checked.
"""
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
import json,sys
from browser_stack import run

ROOT=Path(__file__).resolve().parents[1]
STAFF22="af23e8cd5dd9e45fb7daffb503c86e2bd55618427701b3b048e8988e3fe71abb"
REG20="6de9cac8d8c28f7bb42d3f1a2ea5f48f19fe0ddda49ebf0af91d0c1ad99ed08b"
def digest(data):return sha256(data).hexdigest()
def check_current(staff,reg):
    assert digest(staff.read_bytes())==STAFF22 and digest(reg.read_bytes())==REG20
    pins=ROOT/"src/website/integration"
    staffpin=json.loads((pins/"staff-console-pin.json").read_text())
    regpin=json.loads((pins/"reg-registration-pin.json").read_text())
    assert staffpin["artifact_sha256"]==STAFF22
    with ZipFile(staff) as s,ZipFile(reg) as r:
        contract=s.read("staff_system/console/console-v1.json")
        assert contract==(pins/"staff-console-v1.json").read_bytes() and digest(contract)==staffpin["contract_sha256"]
        desk=json.loads(s.read("staff_system/integration/reg-privacy-pin.json"))
        offline=json.loads(s.read("staff_system/offline/reg-offline-pin.json"))
        assert digest(r.read("reg_system/desk/desk-v1.json"))==desk["contract_sha256"]
        assert digest(r.read("reg_system/offline/offline-v1.json"))==offline["contract_sha256"]
        for local,provider in (("reg-registration-v1.json","reg_system/webapi/registration-v1.json"),("reg-portal-v1.json","reg_system/portal/portal-v1.json")):
            payload=r.read(provider)
            assert payload==(pins/local).read_bytes() and digest(payload)==regpin["contracts"][local]

if __name__=="__main__":run(*(Path(x) for x in sys.argv[1:]),package_check=check_current)
