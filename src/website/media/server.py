"""Test-only TLS binary upload, strict size/type/framing and metadata workflow."""
from http.server import HTTPServer,BaseHTTPRequestHandler
import json,re
from lfc_foundation.security import TlsServerPolicy
from lfc_foundation.values import decode_canonical
from .provider import MediaProvider
from .normalize import MAX_INPUT

ROUTE=re.compile(r"/staff/v1/orgs/([a-f0-9-]{36})/events/([a-f0-9-]{36})/media/([a-f0-9-]{36})/(metadata|content|publish|unpublish)")


class MediaServer(HTTPServer):
    def __init__(self,provider,tls,*,profile,port=0):
        if profile!="test" or type(provider) is not MediaProvider or type(tls) is not TlsServerPolicy:raise ValueError("TEST_MEDIA_REQUIRED")
        self.provider=provider;super().__init__(("127.0.0.1",port),Handler)
        try:self.socket=tls.context().wrap_socket(self.socket,server_side=True)
        except BaseException:self.server_close();raise

    def get_request(self):
        sock,address=super().get_request();sock.settimeout(5);return sock,address


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def respond(self,status,value):
        data=json.dumps(value,separators=(",",":"),sort_keys=True).encode()
        self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(data)));self.send_header("Connection","close");self.end_headers()
        if self.command!="HEAD":self.wfile.write(data)
        self.close_connection=True

    def do_POST(self):
        match=ROUTE.fullmatch(self.path);website=self.headers.get("Authorization","");staff=self.headers.get("X-LFC-Staff-Proof","")
        if not match:return self.respond(404,{"code":"NOT_FOUND"})
        if (not website.startswith("Bearer ") or not staff or len(self.headers.get_all("Authorization",[]))!=1
            or len(self.headers.get_all("X-LFC-Staff-Proof",[]))!=1 or self.headers.get("Cookie") is not None):
            return self.respond(403,{"code":"DENIED"})
        content_type=self.headers.get("Content-Type","")
        command=match.group(4)
        try:
            if self.headers.get("Transfer-Encoding") is not None or len(self.headers.get_all("Content-Length",[]))!=1 or len(self.headers.get_all("Content-Type",[]))!=1:
                raise ValueError
            size=int(self.headers["Content-Length"])
            if command=="content":
                if content_type not in ("image/png","image/jpeg") or not 0<size<=MAX_INPUT:raise ValueError
            elif content_type!="application/json" or not 0<size<=8192:raise ValueError
            raw=self.rfile.read(size)
            if len(raw)!=size:raise ValueError
            payload=raw if command=="content" else decode_canonical(raw)
        except (OSError,ValueError):return self.respond(400,{"code":"INVALID_MEDIA"})
        try:status,value=self.server.provider.invoke(staff,website[7:],*match.groups(),payload,content_type)
        except Exception:status,value=503,{"code":"UNAVAILABLE"}
        self.respond(status,value)

    def do_GET(self):self.respond(405,{"code":"METHOD_DENIED"})
    do_PUT=do_DELETE=do_PATCH=do_HEAD=do_GET
    def send_error(self,code,message=None,explain=None):self.respond(code,{"code":"REQUEST_DENIED"})
