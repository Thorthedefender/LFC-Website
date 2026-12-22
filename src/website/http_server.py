"""Local-only diagnostic/landing server; no authenticated input yet."""
from http.server import HTTPServer,BaseHTTPRequestHandler
import json
from lfc_foundation.security import TlsServerPolicy

from importlib.resources import files
from .presentation.pages import public_page, restricted_page, editorial_page
from .presentation.event_pages import event_page, organization_page
import re
from lfc_foundation.data import LocalStore,StoreConfig
from .editorial.authority import Scope
from .editorial.service import public_view



class LocalServer(HTTPServer):
    def __init__(self,port,runtime,tls=None,assets=None,store_root=None):
        self.runtime=runtime
        self.store_root=store_root
        self.assets = {"/assets/theme.css": (files("website.presentation").joinpath("theme.css").read_bytes(),"text/css; charset=utf-8"),
                       "/assets/navigation.mjs": (files("website.presentation").joinpath("navigation.mjs").read_bytes(),"text/javascript; charset=utf-8")}
        for name,body in (assets or {}).items():
            if name in ("js/lfc-presentation/navigation.mjs","js/lfc-presentation/render.mjs"):
                self.assets["/assets/foundation/"+name.removeprefix("js/")]=(body,"text/javascript; charset=utf-8")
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
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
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
        if self.path in self.server.assets:
            payload,content_type=self.server.assets[self.path]
            return self.respond(200,payload,content_type)
        if self.path=="/about":return self.respond(200,organization_page(),"text/html; charset=utf-8")
        event_match=re.fullmatch(r"/events/([a-f0-9-]{36})/([a-f0-9-]{36})(?:/info/([a-z-]{1,40}))?",self.path)
        if event_match:
            if self.server.store_root is None:return self._json(404,{"code":"NOT_FOUND"})
            try:
                org,event,section=event_match.groups()
                with LocalStore(StoreConfig(self.server.store_root,"LFC-Website","test")) as store:
                    page=event_page(store,Scope(org,event),section or "event-home")
                if page is not None:return self.respond(200,page,"text/html; charset=utf-8")
                return self._json(404,{"code":"NOT_FOUND"})
            except Exception:return self._json(503,{"code":"UNAVAILABLE"})
        match=re.fullmatch(r"/events/([a-f0-9-]{36})/([a-f0-9-]{36})/pages/([a-z0-9-]{1,80})",self.path)
        if match and self.server.store_root is not None:
            try:
                org,event,slug=match.groups()
                with LocalStore(StoreConfig(self.server.store_root,"LFC-Website","test")) as store:
                    value=public_view(store,Scope(org,event),slug)
                if value is not None:return self.respond(200,editorial_page(self.path,value),"text/html; charset=utf-8")
            except Exception:return self._json(503,{"code":"UNAVAILABLE"})
            return self._json(404,{"code":"NOT_FOUND"})
        page=public_page(self.path)
        if page is not None:return self.respond(200,page,"text/html; charset=utf-8")
        if self.path in ("/staff","/attendee") or self.path.startswith("/staff/") or self.path.startswith("/attendee/"):
            return self.respond(403,restricted_page(self.path),"text/html; charset=utf-8")
        return self._json(404,{"code":"NOT_FOUND"})

    def do_POST(self):self._json(405,{"code":"METHOD_DENIED"})
    do_PUT=do_DELETE=do_PATCH=do_HEAD=do_POST
    def send_error(self,code,message=None,explain=None):self._json(code,{"code":"REQUEST_DENIED"})
