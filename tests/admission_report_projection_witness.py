"""Exact local Registration owning output → Staff dashboard HTML witness.

Supply the verified published Registration 013.15 checkout and exact
Foundation65 on PYTHONPATH. No transport or live authorization claim.
"""
from pathlib import Path
from hashlib import sha256
import subprocess,sys
from lfc_foundation.security import SecretValue
from website.editorial.authority import Scope
from website.integration.staff_sessions import StaffSession
from website.presentation.operations import staff_dashboard

REG="4b52bee3b82b356e46feb3865b4e6045b978cf05"

def main(root):
    text=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    if text!=REG or subprocess.check_output(["git","-C",str(root),"status","--porcelain"],text=True).strip():
        raise SystemExit("Exact clean Registration candidate required")
    contract=root/"src/reg_system/reporting/admission-observation-v1.json"
    from website.integration.admission_observation import PIN_SHA,PIN_TREE
    assert subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD^{tree}"],text=True).strip()==PIN_TREE
    assert sha256(contract.read_bytes()).hexdigest()==PIN_SHA
    sys.path[:0]=[str(root/"src"),str(root/"tests")]
    from round4_admission_metrics import AdmissionMetricsTest
    f=AdmissionMetricsTest()
    try:
        f.setUp()
        adapter,token,scanner,actor=f._authorized_desk()
        for i in range(5):f.scan(-120,i)
        for i in range(5,15):f.scan(-1,i)
        f.scan(-1,15,offline=True);f.scan(-1,16,offline=True)
        f.scan(0,5,result="already-confirmed");f.scan(0,result="invalid")
        payload=adapter.summary(token,f.scope)
        scope=Scope(f.scope.org_id,f.scope.event_id)
        now=f.epoch
        session=StaffSession(scope,SecretValue(b"separate-synthetic-staff-proof"),now+300,
                             "synthetic",SecretValue(token.encode()))
        ctx={"org_id":scope.org_id,"event_id":scope.event_id,"staff_mfa":True,
             "expires_at_epoch":now+300}
        view={"event_id":scope.event_id,"tasks":[],"announcements":[],"inventory":[],"truncated":False}
        page=staff_dashboard(view,session,ctx,now,admission_observation=payload).decode()
        assert '<th scope="row">Last 1 minute</th><td>12</td><td>10</td><td>2</td><td>1</td><td>1</td>' in page
        assert "Elevated direct recorded activity" in page
        assert f.actor not in page and f.operator not in page and token not in page
        assert "Stale observation" in staff_dashboard(view,session,ctx,now+61,admission_observation=payload).decode()
        assert "Admission observation unavailable" in staff_dashboard({**view,"event_id":f.other.event_id},session,ctx,now,admission_observation=payload).decode()
        print("Exact local Reg 013.15 authorized aggregate, unique/direct/reconciled/rejected/duplicate dashboard rows, privacy, stale and wrong-event display passed.")
    finally:f.doCleanups()

if __name__=="__main__":main(Path(sys.argv[1]).resolve())
