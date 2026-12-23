"""Actual headless Chrome rendered fixture, keyboard/mobile layout and protected UI."""
from pathlib import Path
from hashlib import sha256
from base64 import b64encode
import sys,uuid,tempfile
from io import BytesIO
from PIL import Image
from qr_decode import decode_pgm
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from demo import check_packages,verified_foundation

def run(candidate,staff,reg,chrome,*,package_check=check_packages):
    package_check(staff,reg)
    with verified_foundation(candidate) as (_,assets):
        sys.path.insert(0,str(staff.absolute()));sys.path.insert(0,str(reg.absolute()))
        from devstack.stack import stack
        with stack(assets) as demo, sync_playwright() as p:
            # Exact ephemeral test certificate SPKI. No general TLS ignore.
            cert=x509.load_pem_x509_certificate(demo["ca"].read_bytes())
            spki=cert.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)
            pin=b64encode(sha256(spki).digest()).decode()
            browser=p.chromium.launch(executable_path=str(chrome),headless=True,args=["--ignore-certificate-errors-spki-list="+pin])
            try:
                origin=demo["url"]
                def context(width,height):return browser.new_context(viewport={"width":width,"height":height},device_scale_factor=2 if width<600 else 1)
                def layout(page):
                    assert page.locator("main h1").count()==1
                    widths=page.evaluate("({inner:innerWidth,scroll:document.documentElement.scrollWidth})")
                    assert widths["scroll"]<=widths["inner"]+1,widths
                    assert page.locator("main").is_visible()
                def login(page,role):
                    page.goto(origin+"/__fixture/signin");page.get_by_label("Role").select_option(role);page.get_by_label("Code").fill(demo["codes"][role]);page.get_by_role("button",name="Enter fixture session").click();page.wait_for_url(origin+("/attendee" if role=="attendee" else "/staff" if role=="staff" else "/staff/editorial"),timeout=5000)
                for width,height in ((390,844),(1280,800)):
                    c=context(width,height);page=c.new_page()
                    assert page.goto(origin+"/").status==200;layout(page)
                    page.keyboard.press("Tab")
                    assert page.locator(":focus").inner_text()=="Skip to content"
                    page.keyboard.press("Enter")
                    assert page.locator(":focus").get_attribute("id")=="main"
                    for path,text in (("/schedule","Welcome to LFC"),("/registration","Demo weekend pass"),("/vendors","Synthetic Artist")):
                        assert page.goto(origin+path).status==200;layout(page);assert page.get_by_text(text,exact=True).is_visible()
                    assert page.goto(origin+"/attendee").status==403
                    assert page.goto(origin+"/staff").status==403
                    c.close()
                c=context(390,844);page=c.new_page();login(page,"attendee")
                assert page.url.endswith("/attendee");layout(page)
                # Real mobile layout, not just a stylesheet assertion: labeled
                # fields and their associated action occupy separate full rows.
                field=page.get_by_label("Display name");action=page.get_by_role("button",name="Create event profile")
                bounds=field.bounding_box();button_bounds=action.bounding_box()
                assert bounds and button_bounds and bounds["height"]>=44 and button_bounds["height"]>=44
                assert button_bounds["y"]>=bounds["y"]+bounds["height"] and abs(button_bounds["width"]-bounds["width"])<2
                field.fill("Synthetic browser demo");action.click()
                reference=page.get_by_text("Registration reference:",exact=False).locator("code").inner_text();assert str(uuid.UUID(reference))==reference
                page.get_by_role("button",name="Reserve and add to cart").click();page.get_by_text("Cart: added",exact=True).wait_for()
                page.get_by_role("button",name="Review and create order").click();page.get_by_text("Order: pending",exact=True).wait_for()
                page.get_by_role("button",name="Simulate test payment (no real charge)").click();page.get_by_text("Synthetic payment: captured",exact=True).wait_for()
                page.get_by_role("link",name="View order and receipt").click();assert page.get_by_text("Receipt available for this order.").is_visible();layout(page)
                page.get_by_role("button",name="Request signed badge 1").click();assert page.get_by_text("Signed test badge from Registration-System.",exact=False).is_visible();layout(page)
                credential=page.locator("main code").inner_text();assert 50<len(credential)<=2048
                bitmap=page.get_by_role("img",name="Signed test admission QR").screenshot()
                with tempfile.TemporaryDirectory() as td:
                    sample=Path(td)/"fixture.pgm"
                    Image.open(BytesIO(bitmap)).convert("L").save(sample,format="PPM")
                    assert decode_pgm(sample)==credential.encode()
                assert page.goto(origin+"/staff").status==403;c.close()
                c=context(1280,800);page=c.new_page();login(page,"staff")
                assert page.url.endswith("/staff");layout(page)
                assert page.goto(origin+"/staff/console/finance").status==200;layout(page)
                assert page.get_by_text("1000",exact=False).count()>0
                assert page.goto(origin+"/staff/console/desk").status==200
                scan=str(uuid.uuid4())
                for _ in range(2):
                    page.locator("#desk-checkin-scan_id").fill(scan);page.locator("#desk-checkin-credential").fill(credential)
                    page.get_by_role("button",name="Check in signed test badge").click()
                    assert page.get_by_text("confirmed",exact=True).is_visible()
                page.get_by_label("Attendee registration reference (UUID)").fill(reference);page.get_by_role("button",name="Lookup attendee").click()
                assert page.get_by_role("heading",name="Synthetic browser demo").is_visible()
                page.get_by_label("Select authorized badge").select_option(index=0);page.get_by_role("button",name="Review badge replacement").click()
                assert page.get_by_role("heading",name="Review test badge replacement").is_visible()
                page.get_by_role("button",name="Confirm exact badge replacement").click();layout(page)
                assert page.get_by_role("heading",name="Replacement revision 2").is_visible()
                bitmap=page.get_by_role("img",name="Signed test admission QR").screenshot()
                with tempfile.TemporaryDirectory() as td:
                    sample=Path(td)/"replacement.pgm"
                    bounds=page.get_by_role("img",name="Signed test admission QR").bounding_box()
                    assert abs(bounds["width"]-bounds["height"])<0.01,bounds
                    pixels=Image.open(BytesIO(bitmap)).convert("L")
                    # Chromium clips a fractional-position square to enclosing
                    # integral device pixels; at most one edge pixel is extra.
                    assert abs(pixels.width-pixels.height)<=1,pixels.size
                    side=min(pixels.size);pixels.crop((0,0,side,side)).save(sample,format="PPM")
                    replacement_token=decode_pgm(sample).decode()
                assert replacement_token!=credential and replacement_token.startswith("LFCB1.")
                for token,expected in ((credential,"revoked-or-unknown"),(replacement_token,"already-confirmed")):
                    page.locator("#desk-checkin-scan_id").fill(str(uuid.uuid4()));page.locator("#desk-checkin-credential").fill(token)
                    page.get_by_role("button",name="Check in signed test badge").click();assert page.get_by_text(expected,exact=True).is_visible()
                # Actual browser management choices, review and owning state transition.
                assert page.goto(origin+"/staff/console/program").status==200;layout(page)
                assert page.get_by_text("Welcome to LFC",exact=False).count()>0
                page.locator("#panel-cancel-item_id").select_option(index=0)
                page.get_by_role("button",name="Review panel cancellation").click()
                assert page.get_by_role("heading",name="Review exact panel cancellation").is_visible()
                page.get_by_role("button",name="Cancel unsent review").click()
                assert page.locator("#panel-cancel-item_id").is_visible()
                page.locator("#panel-cancel-item_id").select_option(index=0)
                page.get_by_role("button",name="Review panel cancellation").click()
                page.get_by_role("button",name="Confirm exact operation").click();layout(page)
                assert page.get_by_text("cancelled",exact=True).is_visible()
                assert page.locator("#panel-cancel-item_id").count()==0
                assert page.goto(origin+"/staff/console/vendors").status==200;layout(page)
                page.locator("#vendor-cancel-application").select_option(index=0)
                page.get_by_role("button",name="Review vendor cancellation").click()
                assert page.get_by_role("heading",name="Review exact vendor cancellation").is_visible()
                page.get_by_role("button",name="Confirm exact operation").click()
                assert page.get_by_text("cancelled",exact=True).is_visible()
                assert page.locator("#vendor-cancel-application").count()==0
                assert page.goto(origin+"/staff/console/shifts").status==200;layout(page)
                assert page.get_by_text("Test registration shift",exact=False).count()>0
                page.locator("#shift-apply-shift").select_option(index=0)
                page.get_by_role("button",name="Review shift request",exact=True).click()
                assert page.get_by_role("heading",name="Review exact request selected shift").is_visible()
                page.get_by_role("button",name="Confirm exact shift operation").click();assert page.get_by_text("pending",exact=True).is_visible()
                page.locator("#shift-assign-shift").select_option(index=0)
                page.locator("#shift-assign-member").select_option(index=0)
                page.get_by_role("button",name="Review member assignment").click()
                assert page.get_by_role("heading",name="Review exact assign selected member").is_visible()
                page.get_by_role("button",name="Confirm exact shift operation").click();assert page.get_by_text("assigned",exact=True).is_visible()
                assert page.goto(origin+"/staff/operations").status==200;layout(page)
                assert page.get_by_text("Synthetic registration preparation",exact=True).count()>0
                for label,target in (("Review start task","in-progress"),("Review complete task","completed")):
                    page.get_by_role("button",name=label,exact=True).click()
                    assert page.get_by_role("heading",name="Review exact task transition").is_visible()
                    page.get_by_role("button",name="Confirm exact task transition").click()
                    assert page.get_by_text("Owning Staff confirmed task "+target+".",exact=True).is_visible()
                    layout(page)
                assert page.get_by_role("button",name="Review complete task").count()==0
                page.get_by_label("Notice title").fill("Synthetic browser announcement")
                page.get_by_label("Internal notice text").fill("Test-only internal shift information.")
                page.get_by_role("button",name="Review internal notice publication").click()
                assert page.get_by_role("heading",name="Review exact internal notice publication").is_visible()
                page.get_by_role("button",name="Confirm exact notice operation").click();assert page.get_by_text("Owning Staff confirmed internal notice publication.",exact=True).is_visible()
                assert page.get_by_text("Synthetic browser announcement",exact=True).count()>0
                page.get_by_label("Current published notice").select_option(index=0)
                page.get_by_role("button",name="Review internal notice withdrawal").click()
                page.get_by_role("button",name="Confirm exact notice operation").click();assert page.get_by_text("Owning Staff confirmed internal notice withdrawal.",exact=True).is_visible()
                assert page.get_by_text("Synthetic browser announcement",exact=True).count()==0
                assert page.goto(origin+"/attendee").status==403;c.close()
                print("Actual Chrome desktop/mobile, keyboard skip focus, real attendee form checkout/receipt/badge, Staff finance, duplicate check-in, reviewed badge replacement QR and unchanged admission, typed program/vendor review and actual cancellation, reviewed shift request/member assignment, workboard start/complete and internal notice publish/withdraw, and realm isolation passed.")
            finally:browser.close()
if __name__=="__main__":run(*(Path(s) for s in sys.argv[1:]))
