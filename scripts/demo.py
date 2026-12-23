"""Launch or validate a disposable, synthetic-only, complete LFC development stack."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
from urllib.parse import urlencode
from urllib.request import Request,build_opener,HTTPSHandler,HTTPCookieProcessor
from urllib.error import HTTPError
from http.cookiejar import CookieJar
from html.parser import HTMLParser
import json,ssl,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from website.bootstrap import verified_foundation
from devstack.current_packages import check_common

def check_packages(staff,reg):
    """Historical exact-provider test helper; launcher uses check_common."""
    pin=json.loads((ROOT/"src/website/integration/staff-console-pin.json").read_text())
    if sha256(staff.read_bytes()).hexdigest()!=pin["artifact_sha256"]:raise ValueError("Staff package pin mismatch")
    with ZipFile(staff) as z:
        if sha256(z.read("staff_system/console/console-v1.json")).hexdigest()!=pin["contract_sha256"]:raise ValueError("Staff contract mismatch")
        regpin=json.loads(z.read("staff_system/integration/reg-privacy-pin.json"))
    if sha256(reg.read_bytes()).hexdigest()!=regpin["artifact_sha256"]:raise ValueError("Reg package pin mismatch")

class Inputs(HTMLParser):
    def __init__(self,raw):
        super().__init__();self.fields={};self.feed(raw.decode())
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="input" and "name" in a and "value" in a:self.fields[a["name"]]=a["value"]

def verify(demo):
    origin=demo["url"];context=ssl.create_default_context(cafile=str(demo["ca"]))
    def browser():return build_opener(HTTPSHandler(context=context),HTTPCookieProcessor(CookieJar()))
    def request(opener,path,data=None,origin_header=origin):
        body=None if data is None else urlencode(data).encode()
        headers={} if data is None else {"Content-Type":"application/x-www-form-urlencoded","Origin":origin_header}
        try:
            with opener.open(Request(origin+path,data=body,headers=headers),timeout=5) as r:return r.status,r.read()
        except HTTPError as e:return e.code,e.read()
    public=browser();staff=browser();attendee=browser()
    for path,expected in (("/",b"LFC"),("/registration",b"Demo weekend pass"),("/schedule",b"Welcome to LFC")):
        status,body=request(public,path);assert status==200 and expected in body,(path,status)
    p=f"/public/v1/orgs/{demo['org']}/events/{demo['event']}/content"
    assert json.loads(request(public,p)[1])["pages"][0]["slug"]=="venue-travel"
    assert request(public,"/attendee")[0]==403
    assert request(public,"/staff")[0]==403
    code=demo["codes"]["attendee"]
    assert request(attendee,"/__fixture/signin",{"role":"attendee","code":code},origin_header="https://not-local.invalid")[0]==403
    status,html=request(attendee,"/__fixture/signin",{"role":"attendee","code":code})
    assert status==200 and b"attendee" in html.lower()
    assert request(public,"/__fixture/signin",{"role":"attendee","code":code})[0]==403
    csrf=Inputs(html).fields["csrf"]
    status,html=request(attendee,"/attendee/profile",{"csrf":csrf,"display_name":"Synthetic demo attendee"});assert status==200
    fields=Inputs(html).fields
    status,html=request(attendee,"/attendee/reserve",{"csrf":csrf,"tier_id":fields["tier_id"],"request_id":fields["request_id"],"quantity":"1"});assert status==200 and b"Cart: added" in html
    status,html=request(attendee,"/attendee/checkout",{"csrf":csrf});assert status==200 and b"Order: pending" in html
    status,html=request(attendee,"/attendee/test-payment",{"csrf":csrf});assert status==200 and b"Synthetic payment: captured" in html
    assert request(staff,"/__fixture/signin",{"role":"staff","code":demo["codes"]["staff"]})[0]==200
    status,html=request(staff,"/staff/console/finance");assert status==200 and b"1000" in html,(status,html[:100])
    assert request(attendee,"/staff")[0]==403
    editor=browser();publisher=browser()
    assert request(editor,"/__fixture/signin",{"role":"editor","code":demo["codes"]["editor"]})[0]==200
    assert request(publisher,"/__fixture/signin",{"role":"publisher","code":demo["codes"]["publisher"]})[0]==200
    with ThreadPoolExecutor(max_workers=4) as workers:
        results=list(workers.map(lambda _: request(browser(),"/schedule")[0],range(20)))
    assert results==[200]*20
    cfg=json.loads(demo["windows_config"].read_text())
    assert cfg["profile"]=="synthetic-test" and cfg["event_id"]==demo["event"] and cfg["fixture_created_epoch_ms"]>0
    from uuid import uuid4
    device=str(uuid4());gateway=cfg["offline_origin"]+f"/staff/v1/orgs/{demo['org']}/events/{demo['event']}/offline-console/{device}/enroll"
    headers={"Authorization":"Bearer "+demo["windows_proofs"]["staff"].read_text(),"X-LFC-Reg-Proof":demo["windows_proofs"]["reg"].read_text(),"Content-Type":"application/json"}
    with browser().open(Request(gateway,data=b"{}",headers=headers),timeout=5) as r:assert json.loads(r.read())=={"state":"enrolled"}
    assert request(public,"/windows-fixture.json")[0]==404
    print("Complete synthetic Website/Staff/Reg TLS stack; public schedule/catalog/content, separate one-time sign-in, actual checkout and Staff finance verified. No live funds.")

def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--candidate",required=True,type=Path);p.add_argument("--staff",required=True,type=Path);p.add_argument("--reg",required=True,type=Path)
    p.add_argument("--serve",action="store_true",help="Explicit local interactive fixture, no real data")
    p.add_argument("--local-accounts",action="store_true",help="Explicit private synthetic attendee signup/login instead of attendee fixture code")
    a=p.parse_args()
    if a.local_accounts and not a.serve:p.error("--local-accounts requires --serve; use the dedicated local account browser test for validation")
    check_common(a.staff,a.reg)
    with verified_foundation(a.candidate) as (_,assets):
        sys.path.insert(0,str(a.staff.absolute()));sys.path.insert(0,str(a.reg.absolute()))
        from devstack.stack import stack
        with stack(assets,local_accounts=a.local_accounts) as demo:
            if not a.serve:verify(demo);return
            print("SYNTHETIC ONLY; certificate and codes are temporary, valid for this local launch.",flush=True)
            print("Public URL:",demo["url"],"Fixture sign-in:",demo["url"]+"/__fixture/signin",flush=True)
            if a.local_accounts:print("Synthetic attendee sign-in:",demo["url"]+"/attendee/signin","Create account:",demo["url"]+"/attendee/create",flush=True)
            print("Public CA for explicit test client:",demo["ca"],flush=True)
            for role,code in demo["codes"].items():print(role,code,flush=True)
            print("Windows fixture configuration:",demo["windows_config"],flush=True)
            print("Private synthetic Staff/Reg proof files (do not share):",demo["windows_proofs"]["staff"],demo["windows_proofs"]["reg"],flush=True)
            print("Public native configuration:",json.dumps({"staff_origin":demo["staff_public"],"website_origin":demo["url"],"org_id":demo["org"],"event_id":demo["event"],"test_ca_file":str(demo["ca"])}),flush=True)
            print("Press Enter or Ctrl+C to stop and erase the disposable stores.",flush=True)
            try:input()
            except (EOFError,KeyboardInterrupt):pass
if __name__=="__main__":main()
