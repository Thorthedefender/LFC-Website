"""Test-only launch gate; never included in production Website package."""
from secrets import token_urlsafe,compare_digest
from urllib.parse import parse_qs
from time import monotonic
from website.http_server import Handler
from website.presentation.pages import layout

class FixtureLogin:
    def __init__(self,logins):
        self.codes={role:token_urlsafe(24) for role in logins}
        self.logins=logins;self.start=monotonic();self.attempts=0
    def exchange(self,role,code):
        self.attempts+=1
        if self.attempts>20 or monotonic()-self.start>600:return None
        expected=self.codes.get(role)
        if expected is None or not compare_digest(expected,code):return None
        del self.codes[role]
        return self.logins[role]()

class FixtureHandler(Handler):
    def do_GET(self):
        if self.path!="/__fixture/signin":return super().do_GET()
        if self.headers.get("Host")!=f"127.0.0.1:{self.server.server_port}" or self.headers.get("Authorization"):return self._json(403,{"code":"DENIED"})
        form='<p>Synthetic test only. Enter a single-use fixture code from the launcher terminal. No real account or payment.</p><form method="post" action="/__fixture/signin"><label>Role <select name="role"><option>attendee</option><option>staff</option><option>editor</option><option>publisher</option></select></label><label>Code <input name="code" type="password" required maxlength="64" autocomplete="off"></label><button>Enter fixture session</button></form>'
        return self.respond(200,layout("/__fixture/signin","Synthetic LFC test sign-in",form),"text/html; charset=utf-8")
    def do_POST(self):
        if self.path!="/__fixture/signin":return super().do_POST()
        host=f"127.0.0.1:{self.server.server_port}"
        if (self.headers.get("Host")!=host or self.headers.get("Origin")!="https://"+host or
            self.headers.get("Authorization") is not None or self.headers.get("Transfer-Encoding") is not None or
            len(self.headers.get_all("Content-Length",[]))!=1 or self.headers.get("Content-Type")!="application/x-www-form-urlencoded"):
            return self._json(403,{"code":"DENIED"})
        try:
            n=int(self.headers["Content-Length"])
            if not 1<=n<=256:raise ValueError
            raw=self.rfile.read(n)
            if len(raw)!=n:raise ValueError
            fields=parse_qs(raw.decode(),strict_parsing=True,max_num_fields=2)
            if set(fields)!={"role","code"} or any(len(v)!=1 for v in fields.values()):raise ValueError
            result=self.server.fixture_login.exchange(fields["role"][0],fields["code"][0])
        except Exception:return self._json(403,{"code":"DENIED"})
        if result is None:return self._json(403,{"code":"DENIED"})
        path,cookie=result
        self.send_response(303);self.send_header("Location",path);self.send_header("Set-Cookie",cookie)
        self.send_header("Cache-Control","no-store");self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Length","0");self.send_header("Connection","close");self.end_headers();self.close_connection=True
