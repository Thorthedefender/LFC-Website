"""Actual two-convention browser and owning-scope isolation, one synthetic org."""
from base64 import b64encode
from contextlib import ExitStack
from hashlib import sha256
from http.client import HTTPSConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import ssl,sys
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(Path(sys.argv[5]).resolve() if len(sys.argv)>5 else ROOT/"src"),str(ROOT/"scripts")]
from website.bootstrap import verified_foundation
from devstack.current_packages import check_common


def run(candidate,staff,reg,chrome):
    check_common(staff,reg)
    with verified_foundation(candidate) as (_,assets):
        sys.path[:0]=[str(staff),str(reg)]
        from devstack.seeds import Fixture
        from devstack.stack import stack
        with TemporaryDirectory(prefix="lfc-two-conventions-") as directory,ExitStack() as cleanup:
            root=Path(directory)
            first=Fixture(root,label="Alpha")
            second=Fixture(root,org=first.org,label="Beta")
            assert first.org==second.org and first.event!=second.event
            assert first.convention!=second.convention and first.venue!=second.venue
            for name in ("staff_root","reg_root","web_root"):
                assert getattr(first,name)==getattr(second,name)
            a=cleanup.enter_context(stack(assets,public_bench=True,local_accounts=True,private_bench=True,fixture=first))
            b=cleanup.enter_context(stack(assets,public_bench=True,local_accounts=True,private_bench=True,fixture=second))
            assert first.tier!=second.tier
            def request(demo,origin,path,headers=None):
                endpoint=urlsplit(origin)
                tls=ssl.create_default_context(cafile=str(demo["ca"]));tls.minimum_version=ssl.TLSVersion.TLSv1_3
                conn=HTTPSConnection(endpoint.hostname,endpoint.port,context=tls,timeout=5)
                try:
                    conn.request("GET",path,headers=headers or {})
                    response=conn.getresponse();return response.status,response.read()
                finally:conn.close()
            # Same Staff owning DB, valid proof on one convention cannot read another.
            def dash(demo,fixture,scope):
                path=f"/staff/v1/orgs/{scope.org}/events/{scope.event}/logistics/dashboard"
                return request(demo,demo["staff_logistics"],path,{"Authorization":"Bearer "+fixture.staff_tokens[0].reveal_text()})[0]
            assert dash(a,first,first)==200 and dash(a,first,second)==403
            assert dash(b,second,second)==200 and dash(b,second,first)==403
            pins=[]
            for demo in (a,b):
                cert=x509.load_pem_x509_certificate(demo["ca"].read_bytes())
                pins.append(b64encode(sha256(cert.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)).digest()).decode())
            assert pins[0]!=pins[1]
            playwright=cleanup.enter_context(sync_playwright())
            browser=playwright.chromium.launch(executable_path=str(chrome),headless=True,args=["--ignore-certificate-errors-spki-list="+",".join(pins)])
            cleanup.callback(browser.close)
            contexts=[browser.new_context(viewport={"width":w,"height":h}) for w,h in ((1280,800),(390,844))]
            for context in contexts:cleanup.callback(context.close)
            pages=[context.new_page() for context in contexts]
            for i,(demo,own,other,page) in enumerate(((a,first,second,pages[0]),(b,second,first,pages[1]))):
                origin=demo["public_bench_url"]
                for path,name in (("/schedule","Welcome to LFC"),("/vendors","Synthetic Artist"),("/registration","Demo weekend pass"),
                                  (f"/events/{own.org}/{own.event}/pages/venue-travel","Synthetic venue travel")):
                    assert page.goto(origin+path).status==200
                    expect(page.get_by_text(own.named(name),exact=True).first).to_be_visible()
                    expect(page.get_by_text(other.named(name),exact=True)).to_have_count(0)
                    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
                assert request(demo,origin,f"/events/{other.org}/{other.event}/pages/venue-travel")[0]==404
                assert request(demo,origin,"/staff")[0]==403
            password="Synthetic two convention passphrase 99!"
            handle="test-two-conventions"
            def login(page,origin):
                page.goto(origin+"/attendee/signin")
                page.get_by_label("Synthetic account handle").fill(handle)
                page.get_by_label("Test passphrase",exact=True).fill(password)
                page.get_by_role("button",name="Sign in to test account").click()
                expect(page.get_by_role("heading",name="Attendee account",exact=True)).to_be_visible(timeout=10000)
            def order(page,origin,fixture):
                login(page,origin)
                page.get_by_label("Display name").fill(fixture.named("synthetic attendee"))
                page.get_by_role("button",name="Create event profile").click()
                expect(page.get_by_text("Registration reference:",exact=False)).to_be_visible(timeout=10000)
                page.get_by_role("button",name="Reserve and add to cart").click()
                page.get_by_role("button",name="Review and create order").click()
                link=page.get_by_role("link",name="View order and receipt")
                expect(link).to_be_visible(timeout=10000)
                path=link.get_attribute("href");link.click()
                expect(page.get_by_text("Receipt available for this order.")).to_be_visible()
                return path
            first_origin,second_origin=a["private_bench_url"],b["private_bench_url"]
            page=pages[0];page.goto(first_origin+"/attendee/create")
            page.get_by_label("Synthetic account handle").fill(handle)
            page.get_by_label("Test passphrase",exact=True).fill(password)
            page.get_by_label("Confirm test passphrase").fill(password)
            page.get_by_role("button",name="Create test account").click()
            expect(page.get_by_text("Synthetic account created. Sign in.")).to_be_visible(timeout=10000)
            path_a=order(page,first_origin,first)
            path_b=order(pages[1],second_origin,second)
            assert path_a!=path_b and path_a.startswith("/attendee/orders/") and path_b.startswith("/attendee/orders/")
            for p,origin,foreign in ((pages[0],first_origin,path_b),(pages[1],second_origin,path_a)):
                response=p.goto(origin+foreign)
                if response.status not in (403,404):
                    # The existing protected Website deliberately clears an
                    # uncertain owning-access cookie and redirects to sign-in.
                    prior=response.request.redirected_from
                    assert prior is not None and prior.response().status==303
                    assert p.url==origin+"/attendee/signin"
                expect(p.get_by_text("Receipt available for this order.")).to_have_count(0)
            for p,origin,own in ((pages[0],first_origin,path_a),(pages[1],second_origin,path_b)):
                login(p,origin)
                assert p.goto(origin+own).status==200
                expect(p.get_by_text("Receipt available for this order.")).to_be_visible()
            print("PASS: same owning org, separate conventions/venues/events/catalog/website/schedule/vendor/attendee receipts and cross-event denial.")


if __name__=="__main__":run(*(Path(x).resolve() for x in sys.argv[1:5]))
