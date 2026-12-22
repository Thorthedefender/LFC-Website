"""Local-only diagnostic/landing server; no authenticated input yet."""
from http.server import HTTPServer,BaseHTTPRequestHandler
import json
from lfc_foundation.security import TlsServerPolicy

from importlib.resources import files
from .presentation.pages import public_page, restricted_page, editorial_page
from .presentation.event_pages import event_page, organization_page
from .presentation.operations import schedule_page, staff_dashboard
from .integration.staff import PublicStaffClient
from .integration.staff_sessions import StaffSessions
import re
from urllib.parse import urlsplit,parse_qs
from lfc_foundation.data import LocalStore,StoreConfig
from .editorial.authority import Scope
from .editorial.service import public_view



class LocalServer(HTTPServer):
    def __init__(self,port,runtime,tls=None,assets=None,store_root=None,*,staff_public=None,staff_sessions=None):
        self.runtime=runtime
        self.store_root=store_root
        if staff_public is not None and type(staff_public) is not PublicStaffClient:raise ValueError("STAFF_PUBLIC_REQUIRED")
        if staff_sessions is not None and (type(staff_sessions) is not StaffSessions or tls is None):raise ValueError("TLS_STAFF_SESSION_REQUIRED")
        self.staff_public,self.staff_sessions=staff_public,staff_sessions
        self.secure=tls is not None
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
        if self.headers.get("Authorization") is not None:
            return self._json(400,{"code":"CREDENTIALS_NOT_ACCEPTED"})
        cookie=self.headers.get("Cookie")
        if cookie is not None:
            if (not self.server.secure or self.server.staff_sessions is None or self.path not in ("/staff","/staff/operations")
                or len(self.headers.get_all("Cookie",[]))!=1):
                return self._json(400,{"code":"CREDENTIALS_NOT_ACCEPTED"})
            session=self.server.staff_sessions.get(cookie)
            if session is None:return self.respond(403,restricted_page(self.path),"text/html; charset=utf-8")
            try:
                result=self.server.staff_sessions.client.dashboard(session.token,session.scope)
                return self.respond(200,staff_dashboard(result),"text/html; charset=utf-8")
            except Exception:return self.respond(503,restricted_page(self.path),"text/html; charset=utf-8")
        if self.path in ("/healthz","/readyz"):
            try:code,result=self.server.runtime.report(self.path=="/readyz")
            except Exception:code,result=503,{"code":"NOT_READY"}
            return self._json(code,result)
        if self.path in self.server.assets:
            payload,content_type=self.server.assets[self.path]
            return self.respond(200,payload,content_type)
        try:parsed=urlsplit(self.path)
        except ValueError:return self._json(400,{"code":"INVALID_PATH"})
        if parsed.path=="/schedule" and self.server.staff_public is not None:
            try:
                if parsed.scheme or parsed.netloc or parsed.fragment or len(parsed.query)>500:raise ValueError("Invalid query")
                query=parse_qs(parsed.query,keep_blank_values=True,strict_parsing=True,max_num_fields=2)
                if set(query)-{"room","zone"} or any(len(v)!=1 for v in query.values()):raise ValueError("Invalid query")
            except ValueError:return self._json(400,{"code":"INVALID_FILTER"})
            try:view=self.server.staff_public.projection(self.server.staff_public.scopes[0])
            except Exception:return self.respond(503,public_page("/schedule"),"text/html; charset=utf-8")
            try:page=schedule_page(view,query.get("room",[""])[0],query.get("zone",["America/Chicago"])[0])
            except ValueError:return self._json(400,{"code":"INVALID_FILTER"})
            return self.respond(200,page,"text/html; charset=utf-8")
        if self.path=="/about":return self.respond(200,organization_page(),"text/html; charset=utf-8")
        event_match=re.fullmatch(r"/events/([a-f0-9-]{36})/([a-f0-9-]{36})(?:/info/([a-z-]{1,40}))?",self.path)
        if event_match:
            if self.server.store_root is None:return self._json(404,{"code":"NOT_FOUND"})
            try:
                org,event,section=event_match.groups()
                if self.server.staff_public is None:return self._json(404,{"code":"NOT_FOUND"})
                scope=Scope(org,event)
                if scope not in self.server.staff_public.scopes:return self._json(404,{"code":"NOT_FOUND"})
                self.server.staff_public.projection(scope)
                with LocalStore(StoreConfig(self.server.store_root,"LFC-Website","test")) as store:
                    page=event_page(store,Scope(org,event),section or "event-home")
                if page is not None:return self.respond(200,page,"text/html; charset=utf-8")
                return self._json(404,{"code":"NOT_FOUND"})
            except Exception:return self._json(503,{"code":"UNAVAILABLE"})
        match=re.fullmatch(r"/events/([a-f0-9-]{36})/([a-f0-9-]{36})/pages/([a-z0-9-]{1,80})",self.path)
        if match and self.server.store_root is not None:
            try:
                org,event,slug=match.groups()
                if self.server.staff_public is None:return self._json(404,{"code":"NOT_FOUND"})
                scope=Scope(org,event)
                if scope not in self.server.staff_public.scopes:return self._json(404,{"code":"NOT_FOUND"})
                self.server.staff_public.projection(scope)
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
