"""Local-only diagnostic/landing server; no authenticated input yet."""
from http.server import HTTPServer,BaseHTTPRequestHandler
import json
from lfc_foundation.security import TlsServerPolicy

LANDING=b"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Louisiana Furry Convention | Development</title></head><body><header><h1>Louisiana Furry Convention</h1></header><main><p>Unified public and staff website, development preview.</p><p>Registration and staff access are not yet connected.</p></main></body></html>"""


class LocalServer(HTTPServer):
    def __init__(self,port,runtime,tls=None):
        self.runtime=runtime
        super().__init__(("127.0.0.1",port),Handler)
        if tls is not None:
            if type(tls) is not TlsServerPolicy:
                self.server_close();raise ValueError("TLS policy required")
            try:self.socket=tls.context().wrap_socket(self.socket,server_side=True)
            except BaseException:self.server_close();raise

    def get_request(self):
        sock,address=super().get_request();sock.settimeout(3);return sock,address


class Handler(BaseHTTPRequestHandler):
    server_version="LFC-Website-Local"
    sys_version=""
    def log_message(self,*args):pass

    def respond(self,code,payload,content_type):
        self.send_response(code)
        self.send_header("Content-Type",content_type)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("X-Robots-Tag","noindex, nofollow")
        self.send_header("Content-Length",str(len(payload)))
        self.send_header("Connection","close")
        self.end_headers()
        if self.command!="HEAD":self.wfile.write(payload)
        self.close_connection=True

    def _json(self,code,data):
        self.respond(code,json.dumps(data,separators=(",",":"),sort_keys=True).encode(),"application/json")

    def do_GET(self):
        if self.headers.get("Authorization") is not None or self.headers.get("Cookie") is not None:
            return self._json(400,{"code":"CREDENTIALS_NOT_ACCEPTED"})
        if self.path in ("/healthz","/readyz"):
            try:code,result=self.server.runtime.report(self.path=="/readyz")
            except Exception:code,result=503,{"code":"NOT_READY"}
            return self._json(code,result)
        if self.path=="/":return self.respond(200,LANDING,"text/html; charset=utf-8")
        if self.path in ("/staff","/attendee") or self.path.startswith("/staff/") or self.path.startswith("/attendee/"):
            return self._json(403,{"code":"AUTHENTICATION_UNAVAILABLE"})
        return self._json(404,{"code":"NOT_FOUND"})

    def do_POST(self):self._json(405,{"code":"METHOD_DENIED"})
    do_PUT=do_DELETE=do_PATCH=do_HEAD=do_POST
    def send_error(self,code,message=None,explain=None):self._json(code,{"code":"REQUEST_DENIED"})
