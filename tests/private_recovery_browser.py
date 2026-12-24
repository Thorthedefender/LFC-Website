"""Actual private TEST attendee recovery UI, exact owning Reg32 HTTPS."""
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
        with stack(assets,local_accounts=True,public_bench=True,private_bench=True,staff_browser=True,recovery=True) as demo,sync_playwright() as p:
            cert=x509.load_pem_x509_certificate(demo["ca"].read_bytes())
            pin=b64encode(sha256(cert.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)).digest()).decode()
            browser=p.chromium.launch(executable_path=str(chrome),headless=True,args=["--ignore-certificate-errors-spki-list="+pin])
            origin=demo["private_bench_url"];handle="test-browser-recovery"
            old="Synthetic browser recovery initial phrase 51!"
            new="Synthetic browser recovery replacement 52!"
            mobile=browser.new_context(viewport={"width":390,"height":844});page=mobile.new_page()
            desktop=browser.new_context(viewport={"width":1280,"height":800});dp=desktop.new_page()
            def login(page,password,good=True):
                page.goto(origin+"/attendee/signin")
                page.get_by_label("Synthetic account handle").fill(handle)
                page.get_by_label("Test passphrase",exact=True).fill(password)
                page.get_by_role("button",name="Sign in to test account").click()
                if good:expect(page.get_by_role("heading",name="Attendee account",exact=True)).to_be_visible(timeout=10000)
                else:expect(page.get_by_text("Account request not confirmed.",exact=False)).to_be_visible(timeout=10000)
            def denied_post(path,fields,*,headers=None):
                endpoint=urlsplit(origin)
                tls=ssl.create_default_context(cafile=str(demo["ca"]))
                conn=HTTPSConnection(endpoint.hostname,endpoint.port,context=tls,timeout=5)
                try:
                    conn.request("POST",path,urlencode(fields),{"Origin":origin,"Content-Type":"application/x-www-form-urlencoded",**(headers or {})})
                    response=conn.getresponse();assert response.status==403;response.read()
                finally:conn.close()

            def issue(page):
                page.goto(origin+"/attendee")
                page.get_by_role("link",name="Prepare a recovery code").click()
                page.get_by_label("Current test passphrase").fill(old)
                with page.expect_navigation() as navigation:
                    page.get_by_role("button",name="Create recovery code").click()
                response=navigation.value
                assert response.status==200 and response.headers["cache-control"]=="no-store"
                expect(page.get_by_role("heading",name="Save your one-use recovery code")).to_be_visible()
                code=page.get_by_label("Recovery code (seven days)").input_value()
                assert re.fullmatch(r"[A-Za-z0-9_-]{43}",code) and code not in page.url
                assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
                page.get_by_role("link",name="Back to account").click()
                page.goto(origin+"/attendee/recovery-code")
                expect(page.get_by_label("Recovery code (seven days)")).to_have_count(0)
                return code
            def recover(page,code,good):
                page.goto(origin+"/attendee/signin")
                page.get_by_role("link",name="Recover using your saved code").click()
                page.get_by_label("Synthetic account handle").fill(handle)
                page.get_by_label("Saved recovery code").fill(code)
                page.get_by_label("New test passphrase").fill(new)
                page.get_by_label("Confirm test passphrase").fill(new)
                page.get_by_role("button",name="Recover and sign in again").click()
                if good:expect(page.get_by_text("Recovery completed. Sign in with your new test passphrase.")).to_be_visible(timeout=10000)
                else:expect(page.get_by_text("Request not confirmed.",exact=False)).to_be_visible(timeout=10000)
                assert code not in page.url and code not in page.content()
            try:
                page.goto(origin+"/attendee/create")
                page.get_by_label("Synthetic account handle").fill(handle);page.get_by_label("Test passphrase",exact=True).fill(old)
                page.get_by_label("Confirm test passphrase").fill(old);page.get_by_role("button",name="Create test account").click()
                expect(page.get_by_text("Synthetic account created. Sign in.")).to_be_visible(timeout=10000)
                login(page,old)
                page.get_by_label("Display name").fill("Synthetic recovery visitor")
                page.get_by_role("button",name="Create event profile").click()
                page.get_by_role("button",name="Reserve and add to cart").click()
                page.get_by_role("button",name="Review and create order").click()
                link=page.get_by_role("link",name="View order and receipt")
                expect(link).to_be_visible(timeout=10000);receipt=link.get_attribute("href")
                denied_post("/attendee/recovery-code",{"csrf":"x"*43,"nonce":"x"*43,"current":old},
                    headers={"Origin":"https://other.synthetic.invalid"})
                denied_post("/attendee/recover",{"nonce":"x"*43,"handle":handle,"code":"x"*43,"password":new,"confirm":new})
                first=issue(page);second=issue(page);assert first!=second
                login(dp,old)
                # Sign out to recover; all existing access is revoked by the
                # owning provider, including the independently logged-in desktop.
                page.goto(origin+"/attendee");page.get_by_role("button",name="Sign out").click()
                recover(page,first,False);recover(page,second,True)
                dp.goto(origin+"/attendee")
                expect(dp.get_by_role("heading",name="Attendee test sign-in")).to_be_visible()
                login(page,old,False);recover(page,second,False);login(page,new)
                page.goto(origin+receipt);expect(page.get_by_text("Receipt available for this order.")).to_be_visible()
                assert page.goto(demo["public_bench_url"]+"/attendee/recover").status==403
            finally:desktop.close();mobile.close();browser.close()
        # Existing combined private mode without explicit recovery keeps
        # both recovery forms inaccessible; same exact owning runtime.
        with stack(assets,local_accounts=True,private_bench=True,staff_browser=True) as demo:
            endpoint=urlsplit(demo["private_bench_url"]);tls=ssl.create_default_context(cafile=str(demo["ca"]))
            conn=HTTPSConnection(endpoint.hostname,endpoint.port,context=tls,timeout=5)
            try:
                conn.request("GET","/attendee/recover");res=conn.getresponse();assert res.status==404;res.read()
            finally:conn.close()
        print("PASS actual desktop/mobile recovery code issue/replacement, no-store POST, replay/old password and public/default denial, other browser revocation and receipt continuity.")


if __name__=="__main__":run(*(Path(x).resolve() for x in sys.argv[1:5]))
