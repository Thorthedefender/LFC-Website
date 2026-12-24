"""Actual desktop/mobile private Staff password recovery, retained MFA."""
from pathlib import Path
from hashlib import sha256
from base64 import b64encode
from http.client import HTTPSConnection
from urllib.parse import urlsplit,urlencode
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from playwright.sync_api import sync_playwright,expect
import re,ssl,sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(Path(sys.argv[5]).resolve() if len(sys.argv)>5 else ROOT/"src"),str(ROOT/"scripts")]
from website.bootstrap import verified_foundation
from devstack.current_packages import check_common


def run(candidate,staff,reg,chrome):
    check_common(staff,reg)
    with verified_foundation(candidate) as (_,assets):
        sys.path[:0]=[str(staff),str(reg)]
        from devstack.stack import stack
        with stack(assets,local_accounts=True,public_bench=True,private_bench=True,staff_browser=True,
                   recovery=True,staff_recovery=True) as demo,sync_playwright() as p:
            fixture=demo["staff_browser_fixture"];origin=demo["private_bench_url"]
            cert=x509.load_pem_x509_certificate(demo["ca"].read_bytes())
            pin=b64encode(sha256(cert.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)).digest()).decode()
            browser=p.chromium.launch(executable_path=str(chrome),headless=True,args=["--ignore-certificate-errors-spki-list="+pin])
            mobile=browser.new_context(viewport={"width":390,"height":844});page=mobile.new_page()
            desktop=browser.new_context(viewport={"width":1280,"height":800});dp=desktop.new_page()
            tls=ssl.create_default_context(cafile=str(demo["ca"]))
            old=fixture["password"];new="Synthetic new Staff recovery passphrase 73!"
            def request(path,*,form=None,headers=None,site=origin,status=403):
                u=urlsplit(site);c=HTTPSConnection(u.hostname,u.port,context=tls,timeout=5)
                h=dict(headers or {})
                if form is not None:h={"Content-Type":"application/x-www-form-urlencoded","Origin":site,**h}
                try:
                    c.request("POST" if form is not None else "GET",path,None if form is None else urlencode(form),headers=h)
                    r=c.getresponse();r.read();assert r.status==status,(path,r.status,status)
                finally:c.close()
            def login(page,password,good=True):
                page.goto(origin+"/staff/signin")
                page.get_by_label("Invited test handle").fill(fixture["handle"])
                page.get_by_label("Test passphrase",exact=True).fill(password)
                page.get_by_label("Current authenticator code").fill(fixture["otp"]())
                page.get_by_role("button",name="Sign in to Staff account").click()
                if good:
                    expect(page.get_by_role("heading",name="Staff test account")).to_be_visible(timeout=10000)
                    expect(page.get_by_text("Volunteer",exact=True)).to_be_visible()
                else:expect(page.get_by_text("Sign-in was not confirmed.",exact=False)).to_be_visible(timeout=10000)
            def issue(page):
                page.goto(origin+"/staff");page.get_by_role("link",name="Prepare Staff recovery code").click()
                page.get_by_label("Current test passphrase").fill(old)
                page.get_by_label("Fresh authenticator code").fill(fixture["otp"]())
                with page.expect_navigation() as nav:page.get_by_role("button",name="Create Staff recovery code").click()
                assert nav.value.status==200 and nav.value.headers["cache-control"]=="no-store"
                expect(page.get_by_role("heading",name="Save your one-use Staff recovery code")).to_be_visible()
                value=page.get_by_label("Staff recovery code (up to 24 hours)").input_value()
                assert re.fullmatch(r"[A-Za-z0-9_-]{43}",value) and value not in page.url
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                page.get_by_role("link",name="Back to Staff account").click()
                page.goto(origin+"/staff/recovery-code")
                expect(page.get_by_label("Staff recovery code (up to 24 hours)")).to_have_count(0)
                return value
            def recover(page,value,otp,good):
                page.goto(origin+"/staff/signin")
                page.get_by_role("link",name="Recover using your saved Staff code").click()
                page.get_by_label("Invited test handle").fill(fixture["handle"])
                page.get_by_label("Saved Staff recovery code").fill(value)
                page.get_by_label("New test passphrase").fill(new);page.get_by_label("Confirm test passphrase").fill(new)
                page.get_by_label("Fresh authenticator code").fill(otp)
                page.get_by_role("button",name="Recover Staff account and sign in again").click()
                expect(page.get_by_text("Recovery completed." if good else "Request not confirmed.",exact=False)).to_be_visible(timeout=10000)
                assert value not in page.url and value not in page.content()
            try:
                login(page,old)
                page.goto(origin+"/attendee/create")
                ap="Synthetic independent attendee recovery passphrase"
                page.get_by_label("Synthetic account handle").fill("test-separate-attendee")
                page.get_by_label("Test passphrase",exact=True).fill(ap);page.get_by_label("Confirm test passphrase").fill(ap)
                page.get_by_role("button",name="Create test account").click()
                expect(page.get_by_text("Synthetic account created. Sign in.")).to_be_visible(timeout=10000)
                page.get_by_label("Synthetic account handle").fill("test-separate-attendee")
                page.get_by_label("Test passphrase",exact=True).fill(ap);page.get_by_role("button",name="Sign in to test account").click()
                expect(page.get_by_role("heading",name="Attendee account",exact=True)).to_be_visible(timeout=10000)
                # Separate attendee extension still mounted alongside Staff.
                expect(page.get_by_role("link",name="Prepare a recovery code")).to_be_visible()
                fixture["advance"]();login(dp,old)
                forms=demo["private_bench"].staff_recovery
                token=forms.nonce("/staff/recover","127.0.0.1")
                assert not forms.consume("/staff/recovery-code",token,"127.0.0.1")
                assert not forms.consume("/staff/recover",token,"127.0.0.2")
                assert forms.consume("/staff/recover",token,"127.0.0.1") and not forms.consume("/staff/recover",token,"127.0.0.1")
                request("/staff/recover",form={"nonce":"A"*43,"handle":fixture["handle"],"code":"B"*43,"password":new,"confirm":new,"otp":"000000"})
                request("/staff/recovery-code",form={"nonce":"A"*43,"csrf":"A"*43,"current":old,"otp":"000000"},headers={"Origin":"https://other.invalid"})
                request("/staff/recover",site=demo["public_bench_url"])
                fixture["advance"]();first=issue(dp)
                fixture["advance"]();second=issue(dp);assert first!=second
                dp.goto(origin+"/staff");dp.get_by_role("button",name="Sign out").click()
                fixture["advance"]();recover(dp,first,fixture["otp"](),False)
                wrong="000000" if fixture["otp"]()!="000000" else "111111"
                recover(dp,second,wrong,False)
                fixture["advance"]();recover(dp,second,fixture["otp"](),True)
                # Other Staff cookie revoked; same-browser attendee remains independent.
                page.goto(origin+"/staff");expect(page.get_by_role("heading",name="Staff test sign-in")).to_be_visible()
                page.goto(origin+"/attendee");expect(page.get_by_role("heading",name="Attendee account",exact=True)).to_be_visible()
                fixture["advance"]();recover(dp,second,fixture["otp"](),False)
                login(dp,old,False);login(dp,new)
                dp.get_by_role("button",name="Sign out").click()
            finally:mobile.close();desktop.close();browser.close()
        # Explicit opt-in is independent; no route on default combined or on
        # the Staff-only recovery site for attendee recovery.
        for enabled,denied in ((False,"/staff/recover"),(True,"/attendee/recover")):
            with stack(assets,local_accounts=True,private_bench=True,staff_browser=True,staff_recovery=enabled) as demo:
                u=urlsplit(demo["private_bench_url"]);c=HTTPSConnection(u.hostname,u.port,context=ssl.create_default_context(cafile=str(demo["ca"])),timeout=5)
                try:c.request("GET",denied);r=c.getresponse();assert r.status==404;r.read()
                finally:c.close()
        print("PASS desktop/mobile private Staff recovery with retained MFA, independent opt-ins, replaced/replayed code, wrong OTP, peer/path/Origin denial, Staff-only revocation and unchanged attendee session/role.")

if __name__=="__main__":run(*(Path(x).resolve() for x in sys.argv[1:5]))
