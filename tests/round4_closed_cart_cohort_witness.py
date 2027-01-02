"""Exact current TEST source integration for closed cart stale reservation denial.

Older reviewed witness pins remain unchanged; this successor uses current
Staff and Registration source with the same reviewed contracts.
"""
from hashlib import sha256
from pathlib import Path
import json,sys
from round4_current_browser_cohort_witness import verify_source,ROOT
STAFF_TREE="a4b62364a6a45abc3ecdfb6df69da8470fbabdc3"
REG_TREE="eb5837444b464f6c3501ec54061603f939e21557"

def main(staff,reg,foundation):
    print("Verified exact source blobs:",verify_source(staff,STAFF_TREE),verify_source(reg,REG_TREE),flush=True)
    pin=json.loads((ROOT/"src/website/integration/reg-registration-pin.json").read_bytes())
    for target,member in (("reg-registration-v1.json","reg_system/webapi/registration-v1.json"),
                          ("reg-portal-v1.json","reg_system/portal/portal-v1.json")):
        raw=(reg/"src"/member).read_bytes()
        if sha256(raw).hexdigest()!=pin["contracts"][target] or raw!=(ROOT/"src/website/integration"/target).read_bytes():
            raise ValueError("Reg contract pin mismatch")
    reg_pin=json.loads((reg/"src/reg_system/integration/staff-provider-pin.json").read_bytes())
    raw=(staff/"src/staff_system/integration/event-reference-v1.json").read_bytes()
    if sha256(raw).hexdigest()!=reg_pin["contract_sha256"] or raw!=(reg/"src/reg_system/integration/event-reference-v1.json").read_bytes():
        raise ValueError("Staff contract pin mismatch")
    from registration_views import run_suite
    return run_suite(foundation,staff/"src",reg/"src",expected_migrations=list(range(1,15)),removal_retry=True,closed_cart_guard=True)

if __name__=="__main__":
    if len(sys.argv)!=4:raise SystemExit("Usage: witness EXACT_STAFF_SOURCE EXACT_REG_SOURCE SIGNED_FOUNDATION")
    raise SystemExit(main(*(Path(p).resolve(strict=True) for p in sys.argv[1:])))
