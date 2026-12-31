"""Exact local candidate envelope for Registration-owned admission counts.

This validates a separately authorized observation for rendering only; it
does not obtain a token, contact a provider, or authorize access.
"""
from datetime import datetime,timezone
from hashlib import sha256
from importlib.resources import files
import json
from lfc_foundation.contracts import compile_contract,validate_payload
from lfc_foundation.values import MAX_MINOR,parse_id,parse_timestamp

WINDOWS=("all","last_60m","last_5m","last_1m","preceding_5m")
COUNTS=("recorded_rows","confirmed_rows","unique_confirmed_badges",
        "direct_confirmed_badges","reconciled_confirmed_badges","duplicate_rows",
        "rejected_rows","unclassified_rows")
PIN_SHA="9e30ac98317d89112ee83a6776e98807e9ca5e2d7eee1965da09739f7741578a"
PIN_SOURCE="4b52bee3b82b356e46feb3865b4e6045b978cf05"
PIN_TREE="fed4b256a81d873b44f5f19c5a6f576b7f2611dc"
PATH="/staff/v1/orgs/{org_id}/events/{event_id}/admission-summary/{resource_id}"
OBS_FIELDS={"as_of","scope","windows","record_integrity","unknown_time_rows",
            "direct_recording_rate","lane_breakdown_available","arrival_time_verified"}

def _require(ok):
    if not ok:raise ValueError("INVALID_ADMISSION_OBSERVATION")

def _count(value):
    _require(type(value) is int and 0<=value<=MAX_MINOR)
    return value

def candidate_operation():
    package=files("website.integration")
    pin=json.loads(package.joinpath("admission-observation-pin.json").read_bytes())
    raw=package.joinpath("admission-observation-v1.json").read_bytes()
    _require(pin=={"provider":"LFC-Reg-System","source_commit":PIN_SOURCE,
                  "contract_sha256":PIN_SHA,"source_tree":PIN_TREE,"status":"published-candidate-only"}
             and sha256(raw).hexdigest()==PIN_SHA)
    contract=compile_contract(json.loads(raw))
    operation=contract.operation("admissionSummary")
    _require(contract.provider=="LFC-Reg-System" and set(contract.operations)=={(PATH,"post")}
             and operation.security==("staffBearer",) and operation.permissions==("reg.registration.manage",))
    return operation


def validate_observation(value,org,event,now):
    """Return the exact validated report and age in seconds, never infer access."""
    parse_id(org);parse_id(event)
    validate_payload(candidate_operation().responses["200"],value)
    _require(type(now) is int and 0<=now<253402300800)
    _require(type(value) is dict and set(value)=={"schema_version","provider","synthetic_only","observation"}
             and type(value["schema_version"]) is int and value["schema_version"]==1
             and value["provider"]=="LFC-Reg-System" and value["synthetic_only"] is True)
    o=value["observation"]
    _require(type(o) is dict and set(o)==OBS_FIELDS and type(o["scope"]) is dict
             and o["scope"]=={"org_id":org,"event_id":event}
             and o["lane_breakdown_available"] is False and o["arrival_time_verified"] is False
             and type(o["record_integrity"]) is bool)
    cutoff=parse_timestamp(o["as_of"])
    age=(datetime.fromtimestamp(now,timezone.utc)-cutoff).total_seconds()
    _require(age>=0)
    unknown_time=_count(o["unknown_time_rows"])
    windows=o["windows"]
    _require(type(windows) is dict and set(windows)==set(WINDOWS))
    for row in windows.values():
        _require(type(row) is dict and set(row)==set(COUNTS))
        a,c,u,d,r,dup,reject,unknown=(_count(row[key]) for key in COUNTS)
        _require(a==c+dup+reject+unknown and u<=c and max(d,r)<=u<=d+r<=c)
    for earlier,later in zip(WINDOWS[:3],WINDOWS[1:4]):
        _require(all(windows[earlier][key]>=windows[later][key] for key in COUNTS))
    _require(all(windows["last_60m"][key]>=windows["preceding_5m"][key] for key in COUNTS))
    integrity=unknown_time==0 and all(row["unclassified_rows"]==0 and
                       row["confirmed_rows"]==row["unique_confirmed_badges"] for row in windows.values())
    _require(o["record_integrity"] is integrity)
    rate=o["direct_recording_rate"]
    _require(type(rate) is dict and set(rate)=={"status","current_1m","preceding_5m"})
    current=_count(rate["current_1m"]);prior=_count(rate["preceding_5m"])
    _require(current==windows["last_1m"]["direct_confirmed_badges"] and
             prior==windows["preceding_5m"]["direct_confirmed_badges"])
    expected=("unavailable" if not integrity else "insufficient-baseline" if prior<5 else
              "elevated" if current>=10 and current*5>prior*2 else "not-elevated")
    _require(rate["status"]==expected)
    return o,age
