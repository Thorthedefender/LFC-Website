"""Actual Chromium synthetic LFC account forms with Reg29 private HTTPS issuer."""
from pathlib import Path
from hashlib import sha256
from base64 import b64encode
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from playwright.sync_api import sync_playwright,expect
import sys,ssl
from urllib.parse import urlencode,urlsplit
from http.client import HTTPSConnection

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(Path(sys.argv[5]).resolve() if len(sys.argv)>5 else ROOT/"src"),str(ROOT/"scripts")]
from website.bootstrap import verified_foundation
from devstack.current_packages import check_common


def run(candidate,staff,reg,chrome):
    check_common(staff,reg)
    with verified_foundation(candidate) as (_,assets):
        sys.path.insert(0,str(staff));sys.path.insert(0,str(reg))
        from devstack.stack import stack
        with stack(assets,local_accounts=True,public_bench=True) as demo,sync_playwright() as p:
            assert "attendee" not in demo["codes"]
            cert=x509.load_pem_x509_certificate(demo["ca"].read_bytes())
            spki=cert.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)
            pin=b64encode(sha256(spki).digest()).decode()
            browser=p.chromium.launch(executable_path=str(chrome),headless=True,args=["--ignore-certificate-errors-spki-list="+pin])
            try:
                origin=demo["url"]
                old="synthetic visitor secure passphrase";new="another synthetic visitor passphrase"
                def context():
                    return browser.new_context(viewport={"width":390,"height":844})
                def signin(page,password=old):
                    page.goto(origin+"/attendee")
                    expect(page.get_by_role("heading",name="Attendee test sign-in")).to_be_visible()
                    page.get_by_label("Synthetic account handle").fill("test-visitor")
                    page.get_by_label("Test passphrase",exact=True).fill(password)
                    page.get_by_role("button",name="Sign in to test account").click()
                    expect(page.get_by_role("heading",name="Attendee account",exact=True)).to_be_visible(timeout=10000)
                ctx=context();page=ctx.new_page()
                page.goto(origin+"/");page.get_by_role("navigation",name="Account access").get_by_role("link",name="Attendee access").click()
                expect(page.get_by_role("heading",name="Attendee test sign-in")).to_be_visible()
                page.get_by_role("link",name="Create a test account").click()
                expect(page.get_by_role("heading",name="Create synthetic attendee account")).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                page.get_by_label("Synthetic account handle").fill("test-visitor")
                page.get_by_label("Test passphrase",exact=True).fill(old)
                page.get_by_label("Confirm test passphrase").fill(old)
                reveal=page.get_by_role("button",name="Show passphrase",exact=True)
                expect(reveal).to_be_visible();reveal.click()
                expect(page.locator("#password")).to_have_attribute("type","text")
                expect(page.locator("#confirm")).to_have_attribute("type","password")
                expect(page.get_by_role("button",name="Hide passphrase",exact=True)).to_have_attribute("aria-pressed","true")
                page.get_by_role("button",name="Hide passphrase",exact=True).click()
                expect(page.locator("#password")).to_have_attribute("type","password")
                expect(page.locator("#handle")).to_have_attribute("autocapitalize","none")
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                nojs=browser.new_context(java_script_enabled=False,viewport={"width":390,"height":844})
                plain=nojs.new_page();plain.goto(origin+"/attendee/create")
                expect(plain.locator("#password")).to_have_attribute("type","password")
                assert not plain.locator("button[data-password-toggle]").first.is_visible()
                nojs.close()
                page.get_by_role("button",name="Create test account").click()
                expect(page.get_by_text("Synthetic account created. Sign in.")).to_be_visible(timeout=10000)
                assert old not in page.content()
                # Actual one-use challenge and exact-origin gate on unauthenticated login.
                page.goto(origin+"/attendee/signin")
                csrf=page.locator("input[name=csrf]").get_attribute("value")
                fields={"csrf":csrf,"handle":"test-visitor","password":"incorrect synthetic test passphrase"}
                def post_test(sent_origin):
                    parsed=urlsplit(origin)
                    conn=HTTPSConnection(parsed.hostname,parsed.port,context=ssl.create_default_context(cafile=str(demo["ca"])),timeout=5)
                    try:
                        conn.request("POST","/attendee/signin",urlencode(fields),{"Origin":sent_origin,"Content-Type":"application/x-www-form-urlencoded"})
                        response=conn.getresponse();response.read();return response.status
                    finally:conn.close()
                assert post_test("https://evil.invalid")==403
                assert post_test(origin)==403
                assert post_test(origin)==403
                signin(page)
                cookies=ctx.cookies();att=[c for c in cookies if c["name"]=="lfc_attendee_session"]
                assert len(att)==1 and att[0]["httpOnly"] and att[0]["secure"] and att[0]["sameSite"]=="Strict" and att[0]["path"]=="/attendee"
                assert len(att[0]["value"])==43 and old not in page.content()
                page.get_by_label("Display name").fill("Synthetic visitor")
                page.get_by_role("button",name="Create event profile").click()
                expect(page.get_by_text("Registration reference:",exact=False)).to_be_visible(timeout=10000)
                ref=page.get_by_text("Registration reference:",exact=False).locator("code").inner_text()
                page.get_by_role("button",name="Sign out").click()
                expect(page.get_by_role("heading",name="Attendee test sign-in")).to_be_visible()
                signin(page)
                expect(page.get_by_text(ref,exact=True)).to_be_visible()
                other=context();other_page=other.new_page();signin(other_page)
                page.get_by_role("link",name="Change test passphrase").click()
                expect(page.get_by_role("heading",name="Change test passphrase")).to_be_visible()
                page.get_by_label("Current test passphrase").fill(old)
                page.get_by_label("New test passphrase").fill(new)
                page.get_by_label("Confirm new passphrase").fill(new)
                page.get_by_role("button",name="Show new passphrase",exact=True).click()
                expect(page.locator("#new")).to_have_attribute("type","text")
                expect(page.locator("#current")).to_have_attribute("type","password")
                expect(page.locator("#confirm")).to_have_attribute("type","password")
                page.get_by_role("button",name="Change test passphrase").click()
                expect(page.get_by_role("heading",name="Attendee test sign-in")).to_be_visible(timeout=10000)
                other_page.goto(origin+"/attendee")
                expect(other_page.get_by_role("heading",name="Attendee test sign-in")).to_be_visible()
                assert not other_page.get_by_text(ref,exact=True).is_visible()
                signin(page,new);expect(page.get_by_text(ref,exact=True)).to_be_visible()
                # Ordinary login does not grant Staff scope or public-provider access.
                assert page.goto(origin+"/staff").status==403
                guest=context();gp=guest.new_page()
                assert gp.goto(demo["public_bench_url"]+"/attendee/signin").status in (403,404,405)
                assert gp.goto(demo["public_bench_url"]+"/attendee/create").status in (403,404,405)
                # Return to account then explicit logout after the changed passphrase.
                page.goto(origin+"/attendee");page.get_by_role("button",name="Sign out").click()
                expect(page.get_by_role("heading",name="Attendee test sign-in")).to_be_visible()
                assert old not in page.content() and new not in page.content()
                guest.close();other.close();ctx.close()
            finally:browser.close()
        print("Actual Chromium local synthetic signup/sign-in, one-use CSRF and wrong Origin, protected event profile continuity, password rotation revokes other session, new password login, logout, public/staff separation passed.")

if __name__=="__main__":run(*(Path(x).resolve() for x in sys.argv[1:5]))
