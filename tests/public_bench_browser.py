"""Actual exact-cohort public-only TLS browser hosting and negative tests."""
from pathlib import Path
from base64 import b64encode
from hashlib import sha256
from http.client import HTTPSConnection
import ssl
import sys
from time import monotonic
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from demo import verified_foundation
from devstack.current_packages import check_common


def run(candidate, staff, reg, chrome):
    check_common(staff, reg)
    with verified_foundation(candidate) as (_, assets):
        sys.path[:0] = [str(staff.absolute()), str(reg.absolute())]
        from devstack.stack import stack
        from website.public_bench import PublicBenchBinding

        for bind, peers, probe in (
            ("0.0.0.0", ("192.168.1.2",), False),
            ("8.8.8.8", ("192.168.1.2",), False),
            ("192.168.1.1", ("8.8.8.8",), False),
            ("127.0.0.1", ("127.0.0.1",), False),
            ("127.0.0.1", ("127.0.0.2",), True),
            ("192.168.1.1", (), False),
            ("192.168.1.1", ("192.168.1.2", "192.168.1.2"), False),
        ):
            try:
                PublicBenchBinding(bind, peers, loopback_probe=probe)
            except ValueError:
                pass
            else:
                raise AssertionError("unsafe binding accepted")
        for duration in (0, 901, True):
            try:
                PublicBenchBinding("192.168.1.1", ("192.168.1.2",), lifetime=duration)
            except ValueError:
                pass
            else:
                raise AssertionError("unsafe lifetime accepted")
        PublicBenchBinding("192.168.1.1", ("192.168.1.2",))

        with stack(assets, public_bench=True) as demo:
            origin = demo["public_bench_url"]
            port = urlsplit(origin).port
            server = demo["public_bench"]
            tls = ssl.create_default_context(cafile=str(demo["ca"]))
            tls.minimum_version = ssl.TLSVersion.TLSv1_3

            def request(path, *, method="GET", headers=None, context=tls, source=None):
                connection = HTTPSConnection("127.0.0.1", port, context=context,
                                             source_address=source, timeout=3)
                try:
                    connection.request(method, path, headers=headers or {})
                    response = connection.getresponse()
                    return response.status, response.read(), dict(response.getheaders())
                finally:
                    connection.close()

            def unavailable(**kwargs):
                try:
                    request("/", **kwargs)
                except (OSError, ssl.SSLError):
                    return
                raise AssertionError("untrusted peer, TLS or expired listener accepted")

            assert request("/")[0] == 200
            assert request("/schedule")[0] == 200
            assert b"Demo weekend pass" in request("/registration")[1]
            assert b"Synthetic Artist" in request("/vendors")[1]
            scope = f"/events/{demo['org']}/{demo['event']}"
            assert b"Synthetic venue travel" in request(scope + "/pages/venue-travel")[1]
            assert request("/news")[0] == 200
            assert request("/panels")[0] == 200
            assert request("/assets/theme.css")[0] == 200
            assert request("/assets/navigation.mjs")[0] == 200
            assert origin.encode() in request("/sitemap.xml")[1]
            assert request("/", method="HEAD")[1] == b""
            assert request("/", headers={"Origin": origin})[0] == 200
            assert request("/search?q=venue")[0] == 200
            assert request("/schedule?zone=America%2FChicago")[0] == 200
            for path in ("/staff", "/attendee", "/staff/console", "/__fixture/signin", "/master",
                         "/healthz", "/readyz", "/windows-fixture.json", "/staff-synthetic-proof.txt",
                         "/public/v1/orgs/a/events/b/content", "/assets/../__fixture/signin",
                         "/%73taff", "//staff", "/registration?secret=1"):
                assert request(path)[0] == 403, path
            for headers in ({"Host": "wrong.example"}, {"Host": "127.0.0.1"},
                            {"Origin": "https://wrong.example"}, {"Cookie": "lfc_staff_session=secret"},
                            {"Authorization": "Bearer synthetic"}, {"X-Forwarded-For": "127.0.0.1"},
                            {"X-LFC-Reg-Proof": "secret"}):
                assert request("/", headers=headers)[0] == 403, headers
            for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS", "CONNECT", "TRACE"):
                assert request("/", method=method)[0] == 403, method
            unavailable(source=("127.0.0.2", 0))
            unavailable(context=ssl.create_default_context())

            cert = x509.load_pem_x509_certificate(demo["ca"].read_bytes())
            pin = b64encode(sha256(cert.public_key().public_bytes(
                Encoding.DER, PublicFormat.SubjectPublicKeyInfo)).digest()).decode()
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=str(chrome), headless=True,
                    args=["--ignore-certificate-errors-spki-list=" + pin])
                try:
                    for width, height in ((390, 844), (1280, 800)):
                        context = browser.new_context(viewport={"width": width, "height": height})
                        page = context.new_page()
                        for path, expected in (("/", "Louisiana Furry Convention"),
                                               ("/schedule", "Welcome to LFC"),
                                               ("/registration", "Demo weekend pass"),
                                               ("/vendors", "Synthetic Artist")):
                            assert page.goto(origin + path).status == 200
                            assert page.get_by_text(expected, exact=True).count() > 0
                            assert page.locator("main h1").count() == 1
                            assert page.locator("main").is_visible()
                            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                        for path in ("/staff", "/attendee", "/__fixture/signin"):
                            assert page.goto(origin + path).status == 403
                        context.close()
                finally:
                    browser.close()
            # Force deterministic expiry without waiting fifteen minutes; deadline is server-owned.
            server.deadline = monotonic() - 1
            unavailable()
    print("Public bench verified: exact Foundation/Staff/Reg, trusted TLS, actual desktop/mobile Chromium, private routes/credentials/methods/wrong host/peer/expiry denied.")


if __name__ == "__main__":
    run(*(Path(value).absolute() for value in sys.argv[1:]))
