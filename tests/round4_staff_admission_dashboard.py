"""Local Staff dashboard projection of an exact owning TEST envelope."""
from copy import deepcopy
from datetime import datetime,timezone
import unittest
from lfc_foundation.security import SecretValue
from website.editorial.authority import Scope
from website.integration.staff_sessions import StaffSession
from website.presentation.operations import staff_dashboard

ORG="00000000-0000-4000-8000-000000000001"
EVENT="00000000-0000-4000-8000-000000000002"
CUTOFF="2027-01-15T08:00:00.000Z"
NOW=int(datetime(2027,1,15,8,tzinfo=timezone.utc).timestamp())

def session(scope=None,expires=NOW+300,reg=True):
    return StaffSession(scope or Scope(ORG,EVENT),SecretValue(b"test-fixture"),expires,"synthetic",
                        SecretValue(b"synthetic-reg-proof") if reg else None)
def context(scope=None,expires=NOW+300):
    scope=scope or Scope(ORG,EVENT)
    return {"org_id":scope.org_id,"event_id":scope.event_id,"staff_mfa":True,"expires_at_epoch":expires}
def dashboard(event=EVENT):
    return {"event_id":event,"tasks":[],"announcements":[],"inventory":[],"truncated":False}
def rows(direct=0,offline=0,duplicate=0,rejected=0,unknown=0):
    return {"recorded_rows":direct+offline+duplicate+rejected+unknown,
        "confirmed_rows":direct+offline,"unique_confirmed_badges":direct+offline,
        "direct_confirmed_badges":direct,"reconciled_confirmed_badges":offline,
        "duplicate_rows":duplicate,"rejected_rows":rejected,"unclassified_rows":unknown}
def envelope():
    return {"schema_version":1,"provider":"LFC-Reg-System","synthetic_only":True,
       "observation":{"as_of":CUTOFF,"scope":{"org_id":ORG,"event_id":EVENT},
          "windows":{"all":rows(15,2,3,1),"last_60m":rows(15,2,3,1),
                     "last_5m":rows(15,2,3,1),"last_1m":rows(10,2,2,1),"preceding_5m":rows(5,0,1,0)},
          "record_integrity":True,"unknown_time_rows":0,
          "lane_breakdown_available":False,"arrival_time_verified":False,
          "direct_recording_rate":{"status":"elevated","current_1m":10,"preceding_5m":5}}}

class AdmissionsDashboard(unittest.TestCase):
    def render(self,value,*,staff=None,ctx=None,now=NOW,view=None):
        return staff_dashboard(view or dashboard(),staff or session(),ctx or context(),now,admission_observation=value).decode()
    def test_current_counts_and_limits(self):
        value=envelope();before=deepcopy(value);text=self.render(value)
        self.assertIn("Recorded admissions (TEST)",text)
        self.assertIn("<th scope=\"row\">Last 1 minute</th><td>12</td><td>10</td><td>2</td><td>2</td><td>1</td>",text)
        self.assertIn("Elevated direct recorded activity",text)
        self.assertIn("server synchronization, not arrival time",text)
        self.assertIn("do not measure queue length or wait time",text)
        self.assertEqual(value,before)
    def test_absent_provider_does_not_change_existing_render(self):
        self.assertEqual(staff_dashboard(dashboard()),staff_dashboard(dashboard(),admission_observation=None))
        self.assertNotIn("Recorded admissions",self.render(None))
    def test_wrong_scope_expired_and_unpaired_do_not_render_counts(self):
        value=envelope()
        for args in ({"view":dashboard(ORG)},{"staff":session(reg=False)},{"staff":session(expires=NOW)},
                     {"ctx":context(expires=NOW)},{"ctx":context(Scope(ORG,ORG))}):
            text=self.render(value,**args)
            self.assertIn("Admission observation unavailable",text);self.assertNotIn("<td>12</td>",text)
        value["observation"]["scope"]["event_id"]=ORG
        self.assertIn("Admission observation unavailable",self.render(value))
    def test_future_and_stale_are_distinguished(self):
        self.assertIn("Admission observation unavailable",self.render(envelope(),now=NOW-1))
        text=self.render(envelope(),now=NOW+61)
        self.assertIn("Stale observation",text);self.assertNotIn("<td>12</td>",text)
        self.assertIn("<td>12</td>",self.render(envelope(),now=NOW+60))
    def test_bad_shapes_counts_and_claims_are_unavailable(self):
        fields=(("schema_version",True),("provider","other"),("synthetic_only",False),("extra","private"))
        for field,value in fields:
            bad=envelope();bad[field]=value
            self.assertIn("Admission observation unavailable",self.render(bad))
        for key,value in (("lane_breakdown_available",True),("arrival_time_verified",True),("record_integrity",False)):
            bad=envelope();bad["observation"][key]=value
            self.assertIn("Admission observation unavailable",self.render(bad))
        for key,value in (("direct_confirmed_badges",True),("recorded_rows",999),("duplicate_rows",-1),("actor_id","private")):
            bad=envelope();bad["observation"]["windows"]["last_1m"][key]=value
            self.assertIn("Admission observation unavailable",self.render(bad))
        bad=envelope();bad["observation"]["direct_recording_rate"]["status"]="not-elevated"
        self.assertIn("Admission observation unavailable",self.render(bad))
    def test_exact_contract_pin_and_canonical_integer_limit(self):
        from importlib.resources import files
        from hashlib import sha256
        from lfc_foundation.values import MAX_MINOR
        from website.integration.admission_observation import PIN_SHA,candidate_operation
        package=files("website.integration")
        self.assertEqual(sha256(package.joinpath("admission-observation-v1.json").read_bytes()).hexdigest(),PIN_SHA)
        self.assertEqual(candidate_operation().permissions,("reg.registration.manage",))
        value=envelope();o=value["observation"]
        o["windows"]={"all":rows(MAX_MINOR),"last_60m":rows(1),"last_5m":rows(1),"last_1m":rows(1),"preceding_5m":rows()}
        o["direct_recording_rate"]={"status":"insufficient-baseline","current_1m":1,"preceding_5m":0}
        self.assertIn("<td>"+str(MAX_MINOR)+"</td>",self.render(value))
        o["windows"]["all"]=rows(MAX_MINOR+1)
        self.assertIn("Admission observation unavailable",self.render(value))

    def test_published_commit_and_tree_pin_tampering_held(self):
        import json
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from importlib.resources import files
        from unittest.mock import patch
        from website.integration.admission_observation import PIN_SOURCE,PIN_TREE
        package=files("website.integration")
        self.assertEqual(PIN_SOURCE,"4b52bee3b82b356e46feb3865b4e6045b978cf05")
        self.assertEqual(PIN_TREE,"fed4b256a81d873b44f5f19c5a6f576b7f2611dc")
        with TemporaryDirectory() as root:
            directory=Path(root)
            for name in ("admission-observation-v1.json","admission-observation-pin.json"):
                (directory/name).write_bytes(package.joinpath(name).read_bytes())
            pin=directory/"admission-observation-pin.json"
            exact=json.loads(pin.read_bytes())
            with patch("website.integration.admission_observation.files",return_value=directory):
                self.assertIn("Elevated direct recorded activity",self.render(envelope()))
                for key in ("source_commit","source_tree"):
                    bad={**exact,key:"0"*40}
                    pin.write_text(json.dumps(bad))
                    self.assertIn("Admission observation unavailable",self.render(envelope()))

    def test_modified_candidate_copy_is_held_before_render(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from importlib.resources import files
        from unittest.mock import patch
        package=files("website.integration")
        with TemporaryDirectory() as root:
            directory=Path(root)
            for name in ("admission-observation-v1.json","admission-observation-pin.json"):
                (directory/name).write_bytes(package.joinpath(name).read_bytes())
            with patch("website.integration.admission_observation.files",return_value=directory):
                self.assertIn("Elevated direct recorded activity",self.render(envelope()))
                contract=directory/"admission-observation-v1.json";contract.write_bytes(contract.read_bytes()+b" ")
                self.assertIn("Admission observation unavailable",self.render(envelope()))

    def test_integrity_and_empty_states(self):
        bad=envelope();o=bad["observation"];o["unknown_time_rows"]=1;o["record_integrity"]=False;o["direct_recording_rate"]["status"]="unavailable"
        text=self.render(bad)
        self.assertIn("Record integrity unavailable",text);self.assertNotIn("<td>12</td>",text)
        empty=envelope();o=empty["observation"];o["windows"]={k:rows() for k in o["windows"]};o["direct_recording_rate"]={"status":"insufficient-baseline","current_1m":0,"preceding_5m":0}
        text=self.render(empty)
        self.assertIn("Not enough prior direct records",text)
        self.assertIn("<td>0</td>",text)

if __name__=="__main__":unittest.main()
