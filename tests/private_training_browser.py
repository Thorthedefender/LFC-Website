"""Actual desktop/mobile combined private TEST website, strictly separate accounts."""
from pathlib import Path
from hashlib import sha256
from base64 import b64encode
from http.client import HTTPSConnection
from urllib.parse import urlsplit,urlencode
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from playwright.sync_api import sync_playwright,expect
import ssl,sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(Path(sys.argv[5]).resolve() if len(sys.argv)>5 else ROOT/"src"),str(ROOT/"scripts")]
from website.bootstrap import verified_foundation
from devstack.current_packages import check_common


def run(candidate,staff,reg,chrome):
    check_common(staff,reg)
    with verified_foundation(candidate) as (_,assets):
        sys.path[:0]=[str(staff),str(reg)]
        from devstack.stack import stack
        from website.integration.staff_account_sessions import COOKIE as STAFF_COOKIE
        from website.integration.attendee_sessions import COOKIE as ATTENDEE_COOKIE
        with stack(assets,local_accounts=True,public_bench=True,private_bench=True,staff_browser=True) as demo,sync_playwright() as p:
            fixture=demo["staff_browser_fixture"];origin=demo["private_bench_url"]
            cert=x509.load_pem_x509_certificate(demo["ca"].read_bytes())
            pin=b64encode(sha256(cert.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)).digest()).decode()
            browser=p.chromium.launch(executable_path=str(chrome),headless=True,args=["--ignore-certificate-errors-spki-list="+pin])
            tls=ssl.create_default_context(cafile=str(demo["ca"]))
            def request(path,*,cookie=None,form=None,headers=None,status=403,site=origin):
                u=urlsplit(site);conn=HTTPSConnection(u.hostname,u.port,context=tls,timeout=5)
                h=dict(headers or {})
                if cookie is not None:h["Cookie"]=cookie
                if form is not None:
                    h.setdefault("Origin",site);h["Content-Type"]="application/x-www-form-urlencoded"
                try:
                    conn.request("GET" if form is None else "POST",path,body=None if form is None else urlencode(form),headers=h)
                    response=conn.getresponse();body=response.read().decode()
                    assert response.status==status,(path,response.status,status,body[:100])
                    return body
                finally:conn.close()
            def login(page,password):
                page.goto(origin+"/staff/signin")
                page.get_by_label("Invited test handle").fill(fixture["handle"])
                page.get_by_label("Test passphrase",exact=True).fill(password)
                page.get_by_label("Current authenticator code").fill(fixture["otp"]())
                page.get_by_role("button",name="Sign in to Staff account").click()
                expect(page.get_by_role("heading",name="Staff test account")).to_be_visible(timeout=10000)
                expect(page.get_by_text("Volunteer",exact=True)).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            mobile=browser.new_context(viewport={"width":390,"height":844});page=mobile.new_page()
            desktop=browser.new_context(viewport={"width":1280,"height":800});dp=desktop.new_page()
            try:
                page.goto(origin);expect(page.get_by_role("heading",name="LFC private training")).to_be_visible()
                expect(page.get_by_role("link",name="Staff account")).to_have_count(2)
                login(page,fixture["password"])
                # Same browser: separate Path=/attendee login and cookie, no cross realm use.
                page.goto(origin+"/attendee/create")
                page.get_by_label("Synthetic account handle").fill("test-combined-attendee")
                page.get_by_label("Test passphrase",exact=True).fill("Synthetic attendee combined passphrase")
                page.get_by_label("Confirm test passphrase").fill("Synthetic attendee combined passphrase")
                page.get_by_role("button",name="Create test account").click()
                expect(page.get_by_text("Synthetic account created. Sign in.")).to_be_visible(timeout=10000)
                page.get_by_label("Synthetic account handle").fill("test-combined-attendee")
                page.get_by_label("Test passphrase",exact=True).fill("Synthetic attendee combined passphrase")
                page.get_by_role("button",name="Sign in to test account").click()
                expect(page.get_by_role("heading",name="Attendee account",exact=True)).to_be_visible(timeout=10000)
                cookies={c["name"]:c for c in mobile.cookies()}
                assert cookies[STAFF_COOKIE]["path"]=="/staff" and cookies[ATTENDEE_COOKIE]["path"]=="/attendee"
                assert all(cookies[n]["httpOnly"] and cookies[n]["secure"] and cookies[n]["sameSite"]=="Strict" for n in (STAFF_COOKIE,ATTENDEE_COOKIE))
                assert cookies[STAFF_COOKIE]["value"]!=cookies[ATTENDEE_COOKIE]["value"]
                staff_cookie=STAFF_COOKIE+"="+cookies[STAFF_COOKIE]["value"]
                attendee_cookie=ATTENDEE_COOKIE+"="+cookies[ATTENDEE_COOKIE]["value"]
                staff_sessions=demo["private_bench"].staff_account_login.sessions
                assert staff_sessions.get(staff_cookie,peer="127.0.0.1") is not None
                assert staff_sessions.get(staff_cookie,peer="192.168.1.10") is None
                assert staff_sessions.get(staff_cookie,peer="127.0.0.1") is not None
                forms=demo["private_bench"].staff_account_login
                one=forms.nonce("192.168.1.10")
                assert not forms.consume(one,"192.168.1.11")
                assert forms.consume(one,"192.168.1.10") and not forms.consume(one,"192.168.1.10")
                request("/staff",cookie=attendee_cookie);request("/attendee",cookie=staff_cookie)
                request("/staff/editorial",cookie=staff_cookie,status=404)
                request("/staff/hr",cookie=staff_cookie,status=404)
                request("/owner",cookie=staff_cookie,status=404)
                request("/staff/signin",site=demo["public_bench_url"],status=403)
                request("/staff/logout",cookie=staff_cookie,form={"csrf":"A"*43})
                request("/staff",cookie=staff_cookie,headers={"Authorization":"Bearer "+("A"*43)})
                page.goto(origin+"/staff");expect(page.get_by_role("heading",name="Staff test account")).to_be_visible()
                fixture["advance"]();login(dp,fixture["password"])
                fixture["advance"]()
                dp.get_by_role("link",name="Change test passphrase").click()
                dp.get_by_label("Current test passphrase").fill(fixture["password"])
                dp.get_by_label("New test passphrase").fill("Synthetic staff browser replacement passphrase")
                dp.get_by_label("Confirm new passphrase").fill("Synthetic staff browser replacement passphrase")
                dp.get_by_label("Fresh authenticator code").fill(fixture["otp"]())
                dp.get_by_role("button",name="Change test passphrase").click()
                expect(dp.get_by_role("heading",name="Staff test sign-in")).to_be_visible(timeout=10000)
                page.goto(origin+"/staff");expect(page.get_by_role("heading",name="Staff test sign-in")).to_be_visible(timeout=10000)
                page.goto(origin+"/attendee");expect(page.get_by_role("heading",name="Attendee account",exact=True)).to_be_visible()
                fixture["advance"]();login(dp,"Synthetic staff browser replacement passphrase")
                dp.get_by_role("button",name="Sign out").click()
                expect(dp.get_by_role("heading",name="Staff test sign-in")).to_be_visible(timeout=10000)
                assert not any(c["name"]==STAFF_COOKIE for c in desktop.cookies())
                assert any(c["name"]==ATTENDEE_COOKIE for c in mobile.cookies())
            finally:
                mobile.close();desktop.close();browser.close()
        print("PASS real desktop/mobile private combined website: both account realms, invited staff MFA, separate peer-bound cookie, role display, cross-realm/privileged route/CSRF denial, rotation revokes other staff browser but not attendee, fresh login/logout.")
if __name__=="__main__":run(*(Path(x).resolve() for x in sys.argv[1:5]))
