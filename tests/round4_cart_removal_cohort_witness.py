"""Exact current TEST source integration for cart removal and lost response.

Older reviewed witness pins remain unchanged; this successor uses current
Staff and Registration source with the same reviewed contracts.
"""
from hashlib import sha256
from pathlib import Path
import json,sys
from round4_current_browser_cohort_witness import verify_source,ROOT
STAFF_TREE="3db588375aab041b623961fa4f4b3530c061cbd0"
REG_TREE="c8788ee61c25e0f7645018a9b9a5dd0b86c76c68"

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
    return run_suite(foundation,staff/"src",reg/"src",expected_migrations=list(range(1,15)),removal_retry=True)

if __name__=="__main__":
    if len(sys.argv)!=4:raise SystemExit("Usage: witness EXACT_STAFF_SOURCE EXACT_REG_SOURCE SIGNED_FOUNDATION")
    raise SystemExit(main(*(Path(p).resolve(strict=True) for p in sys.argv[1:])))
