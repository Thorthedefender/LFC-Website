"""Local-only diagnostic/landing server; no authenticated input yet."""
from .integration.workboard import invoke as invoke_workboard
from .integration.staff import TaskConflict
from .integration.shift_workspace import view as shift_view,invoke as invoke_shift,COMMANDS as SHIFT_COMMANDS
from .integration.notice_workspace import invoke as invoke_notice,COMMANDS as NOTICE_COMMANDS,NoticeConflict
from http.server import HTTPServer,BaseHTTPRequestHandler
import json
from lfc_foundation.security import TlsServerPolicy
from lfc_foundation.communication import CommunicationError

from importlib.resources import files
from .presentation.pages import public_page, restricted_page, editorial_page, layout
from .presentation.event_pages import event_page, organization_page
from .presentation.operations import schedule_page, staff_dashboard, parse_schedule_query
from .presentation.console import console_page,SECTIONS,FORMS,_allowed
from .presentation.notices import news_page
from .presentation.applications import vendor_page,panel_page,parse_vendor_query
from .presentation.discovery import records,search_page,sitemap,STATIC
from .media.service import public_media,public_gallery
from .integration.public_content import content as public_content
from .integration.editorial_browser import EditorialBrowser
from .presentation.editorial import editorial_browser_page
from .editorial.authority import EditorialDenied
from email.parser import BytesParser
from email.policy import default as mime_policy
from html import escape as html_escape
from .integration.console_workflow import invoke_form
from .integration.desk_workspace import COMMANDS as DESK_COMMANDS,invoke as invoke_desk,DeskUnavailable
from .integration.program_workspace import COMMANDS as PROGRAM_COMMANDS,invoke as invoke_program,view as program_view
from .integration.console import ConsoleDenied
from .integration.staff import PublicStaffClient
from .integration.staff_sessions import StaffSessions
from .integration.attendee_sessions import AttendeeSessions,COOKIE as ATTENDEE_COOKIE
from .integration.attendee_workflow import dispatch,CART_CHANGED,cart_history
from .integration.receipt_review import confirmed_badge_rows
from .integration.local_login import LocalAttendeeLogin,ROUTES as LOCAL_LOGIN_ROUTES
from .integration.registration import RegistrationClient
from .presentation.registration import catalog_page,account_page,receipt_page,badge_page
import re
from urllib.parse import urlsplit,parse_qs
from lfc_foundation.data import LocalStore,StoreConfig
from .editorial.authority import Scope
from .editorial.service import public_view



SCOPED_LISTING=re.compile(r"/events/([a-f0-9-]{36})/([a-f0-9-]{36})/(schedule|vendors|panels)")

def layout_unavailable_registration():
    return layout("/registration","Ticket availability","<p>No current ticket data. Registration is unavailable.</p>",status="Registration unavailable")


class LocalServer(HTTPServer):
    def __init__(self,port,runtime,tls=None,assets=None,store_root=None,*,staff_public=None,staff_sessions=None,registration=None,attendee_sessions=None,editorial_browser=None,attendee_login=None):
        self.runtime=runtime
        self.store_root=store_root
        if staff_public is not None and type(staff_public) is not PublicStaffClient:raise ValueError("STAFF_PUBLIC_REQUIRED")
        if staff_sessions is not None and (type(staff_sessions) is not StaffSessions or tls is None):raise ValueError("TLS_STAFF_SESSION_REQUIRED")
        self.staff_public,self.staff_sessions=staff_public,staff_sessions
        self.secure=tls is not None
        if registration is not None and type(registration) is not RegistrationClient:raise ValueError("REG_API_REQUIRED")
        if attendee_sessions is not None and (type(attendee_sessions) is not AttendeeSessions or tls is None or attendee_sessions.client is not registration):
            raise ValueError("TLS_ATTENDEE_SESSION_REQUIRED")
        self.registration,self.attendee_sessions=registration,attendee_sessions
        if attendee_login is not None and (type(attendee_login) is not LocalAttendeeLogin or tls is None or attendee_login.sessions is not attendee_sessions):
            raise ValueError("EXPLICIT_TEST_LOCAL_LOGIN_REQUIRED")
        self.attendee_login=attendee_login
        if editorial_browser is not None and (type(editorial_browser) is not EditorialBrowser or tls is None):raise ValueError("EDITORIAL_TLS_REQUIRED")
        self.editorial_browser=editorial_browser
        self.assets = {"/assets/theme.css": (files("website.presentation").joinpath("theme.css").read_bytes(),"text/css; charset=utf-8"),
                       "/assets/navigation.mjs": (files("website.presentation").joinpath("navigation.mjs").read_bytes(),"text/javascript; charset=utf-8")}
        for name,body in (assets or {}).items():
            if name in ("js/lfc-presentation/navigation.mjs","js/lfc-presentation/render.mjs"):
                self.assets["/assets/foundation/"+name.removeprefix("js/")]=(body,"text/javascript; charset=utf-8")
        super().__init__((self.listener_address,port),self.handler_class)
        self.public_origin=f"{'https' if self.secure else 'http'}://{self.listener_address}:{self.server_port}"
        if tls is not None:
            if type(tls) is not TlsServerPolicy:
                self.server_close();raise ValueError("TLS policy required")
            try:self.configure_tls(tls)
            except BaseException:self.server_close();raise

    training_only=False

    def attendee_peer_allowed(self,address):
        return address=="127.0.0.1"

    def attendee_request_allowed(self,handler,*,post=False):
        headers=handler.headers
        origin=self.public_origin
        origins=headers.get_all("Origin",[])
        return (self.secure and self.attendee_peer_allowed(handler.client_address[0])
                and headers.get_all("Host")==[origin.removeprefix("https://")]
                and not any(name.lower().startswith("x-forwarded-") for name in headers.keys())
                and all(headers.get_all(name) is None for name in ("Authorization","Proxy-Authorization","Forwarded",
                    "X-LFC-Reg-Proof","Transfer-Encoding","Content-Encoding","Expect","Upgrade"))
                and (origins==[origin] if post else origins in ([],[origin]))
                and len(headers.get_all("Cookie",[]))<=1)

    @property
    def listener_address(self):return "127.0.0.1"

    @property
    def handler_class(self):return Handler

    def configure_tls(self,tls):
        self.socket=tls.context().wrap_socket(self.socket,server_side=True)

    def get_request(self):
        sock,address=super().get_request();sock.settimeout(3);return sock,address


class Handler(BaseHTTPRequestHandler):
    server_version="LFC-Website-Local"
    sys_version=""
    def log_message(self,*args):pass

    def respond(self,code,payload,content_type,*,clear_attendee=False,clear_staff=False,clear_staff_account=False):
        if code==200 and content_type.startswith("text/html") and self.headers.get("Cookie") is None and not self.path.startswith(("/staff","/attendee")):
            try:
                parsed=urlsplit(self.path)
                path=parsed.path
                if path in {p[0] for p in STATIC} or path=="/search" or SCOPED_LISTING.fullmatch(path) or re.fullmatch(r"/events/[a-f0-9-]{36}/[a-f0-9-]{36}(?:/(?:pages|info)/[a-z0-9-]{1,80})?",path):
                    origin=self.server.public_origin
                    canonical=('<link rel="canonical" href="'+html_escape(origin+path,quote=True)+'">').encode()
                    payload=payload.replace(b"</head>",canonical+b"</head>",1)
            except ValueError:pass
        self.send_response(code)
        self.send_header("Content-Type",content_type)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        # Keep same-origin POST Origin intact; cross-origin referrers remain suppressed.
        self.send_header("Referrer-Policy","same-origin")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.send_header("X-Robots-Tag","noindex, nofollow")
        if clear_staff:self.send_header("Set-Cookie","lfc_staff_session=; Secure; HttpOnly; SameSite=Strict; Path=/staff; Max-Age=0")
        if clear_staff_account:self.send_header("Set-Cookie","lfc_staff_account_session=; Secure; HttpOnly; SameSite=Strict; Path=/staff; Max-Age=0")
        if clear_attendee:self.send_header("Set-Cookie","lfc_attendee_session=; Secure; HttpOnly; SameSite=Strict; Path=/attendee; Max-Age=0")
        self.send_header("Content-Length",str(len(payload)))
        self.send_header("Connection","close")
        self.end_headers()
        if self.command!="HEAD":self.wfile.write(payload)
        self.close_connection=True

    def _json(self,code,data):
        self.respond(code,json.dumps(data,separators=(",",":"),sort_keys=True,ensure_ascii=False).encode(),"application/json")

    def do_GET(self):
        login=self.server.attendee_login
        if login is not None and self.path in LOCAL_LOGIN_ROUTES:return login.get(self)
        if self.headers.get("Authorization") is not None:
            return self._json(400,{"code":"CREDENTIALS_NOT_ACCEPTED"})
        cookie=self.headers.get("Cookie")
        if login is not None and self.path=="/attendee" and cookie is None:
            return login.redirect(self,"/attendee/signin") if login._local(self) else self._json(403,{"code":"DENIED"})
        if cookie is not None and (self.path=="/attendee" or self.path.startswith("/attendee/")):
            if self.server.attendee_sessions is None or len(self.headers.get_all("Cookie",[]))!=1 or not self.server.attendee_request_allowed(self):
                return self._json(403,{"code":"DENIED"})
            session=self.server.attendee_sessions.get(cookie,peer=self.client_address[0])
            if session is None:
                if login is not None and login._local(self):return login.redirect(self,"/attendee/signin",clear=True)
                return self.respond(403,restricted_page(self.path),"text/html; charset=utf-8")
            try:
                if self.path=="/attendee":page=self.attendee_page(session)
                else:
                    match=re.fullmatch(r"/attendee/orders/([a-f0-9-]{36})",self.path)
                    if not match:return self._json(404,{"code":"NOT_FOUND"})
                    value=self.server.registration.receipt(session.token,session.reg_session,match.group(1))
                    lines=self.server.registration.command(session.token,"order-lines",session.bind({"order_id":match.group(1)}))
                    page=receipt_page(value,lines,session,training_only=self.server.training_only)
                return self.respond(200,page,"text/html; charset=utf-8")
            except Exception:
                # Owning access may have expired or been revoked on another
                # device. Never loop a stale local cookie back into login.
                if login is not None and login._local(self):
                    self.server.attendee_sessions.drop(cookie,peer=self.client_address[0])
                    return login.redirect(self,"/attendee/signin",clear=True)
                return self.respond(503,restricted_page(self.path),"text/html; charset=utf-8")
        if cookie is not None:
            if (not self.server.secure or self.server.staff_sessions is None or (self.path not in ("/staff","/staff/operations","/staff/console","/staff/editorial") and not self.path.startswith("/staff/console/"))
                or len(self.headers.get_all("Cookie",[]))!=1):
                return self._json(400,{"code":"CREDENTIALS_NOT_ACCEPTED"})
            session=self.server.staff_sessions.get(cookie)
            if session is None:return self.respond(403,restricted_page(self.path),"text/html; charset=utf-8")
            try:
                console=self.server.staff_sessions.console
                if self.path=="/staff/editorial":
                    if self.server.editorial_browser is None or console is None or session.website_token is None:return self._json(403,{"code":"DENIED"})
                    context=console.session(session.token,session.scope)
                    if not set(context["scope_hints"])&{"website.content.edit","website.content.publish"}:return self._json(403,{"code":"DENIED"})
                    return self.respond(200,editorial_browser_page(session,context),"text/html; charset=utf-8")
                if console is not None and (self.path in ("/staff","/staff/console") or self.path.startswith("/staff/console/")):
                    section=self.path.removeprefix("/staff/console/") if self.path.startswith("/staff/console/") else None
                    context=console.session(session.token,session.scope)
                    if section is not None and (section not in SECTIONS or not _allowed(section,set(context["scope_hints"]))):
                        return self.respond(403,restricted_page(self.path),"text/html; charset=utf-8")
                    result=None;management=None;shift=None
                    if section=="shifts" and "staff.shift.read" in context["scope_hints"]:
                        shift=shift_view(console,session,context)
                    elif section in ("program","vendors"):
                        management=program_view(console,session,section)
                    elif section is not None:
                        permission,commands=SECTIONS[section]
                        if commands and permission in context["scope_hints"]:
                            command=commands[0]
                            body={"limit":50} if command=="incident-queue" else {}
                            if command=="privacy-queue":
                                from lfc_foundation.values import new_id
                                result=console.call(session.token,session.scope,"desk",{"action":"privacy-queue","resource":session.scope.event_id,"body":{},"operation_id":new_id()},session.reg_token)
                            else:result=console.call(session.token,session.scope,command,body,session.reg_token)
                    return self.respond(200,console_page(session,context,section,result,program_view=management,program_now=int(self.server.staff_sessions.clock()),shift_view=shift,directory_read=(section=="personnel" and "staff.membership.read" in context["scope_hints"])),"text/html; charset=utf-8")
                result=self.server.staff_sessions.client.dashboard(session.token,session.scope)
                context=console.session(session.token,session.scope) if console is not None else None
                return self.respond(200,staff_dashboard(result,session,context,int(self.server.staff_sessions.clock())),"text/html; charset=utf-8")
            except ConsoleDenied:return self.respond(403,restricted_page(self.path),"text/html; charset=utf-8")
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
        scoped=SCOPED_LISTING.fullmatch(parsed.path)
        if scoped:
            if parsed.scheme or parsed.netloc or parsed.fragment:return self._json(400,{"code":"INVALID_PATH"})
            org,event,kind=scoped.groups()
            try:scope=Scope(org,event)
            except ValueError:return self._json(404,{"code":"NOT_FOUND"})
            provider=self.server.staff_public
            if provider is None or scope not in provider.scopes:return self._json(404,{"code":"NOT_FOUND"})
            try:
                if kind=="schedule":filters=parse_schedule_query(parsed.query)
                elif kind=="vendors":filters=parse_vendor_query(parsed.query)
                elif parsed.query:raise ValueError("INVALID_FILTER")
            except ValueError:return self._json(400,{"code":"INVALID_FILTER"})
            root=f"/events/{org}/{event}"
            try:
                program=provider.projection(scope)
                vendors=provider.projection(scope,"vendors") if kind=="vendors" else None
            except CommunicationError as exc:
                if exc.status==404:return self._json(404,{"code":"NOT_FOUND"})
                return self._json(503,{"code":"UNAVAILABLE"})
            except Exception:return self._json(503,{"code":"UNAVAILABLE"})
            try:
                if kind=="schedule":page=schedule_page(program,*filters,event_root=root)
                elif kind=="vendors":page=vendor_page(vendors,*filters,event_root=root,event_label=program["event_label"])
                else:page=panel_page(program,event_root=root)
            except ValueError:return self._json(400,{"code":"INVALID_FILTER"})
            return self.respond(200,page,"text/html; charset=utf-8")
        if parsed.path=="/schedule" and self.server.staff_public is not None:
            try:
                if parsed.scheme or parsed.netloc or parsed.fragment or len(parsed.query)>500:raise ValueError("Invalid query")
                filters=parse_schedule_query(parsed.query)
            except ValueError:return self._json(400,{"code":"INVALID_FILTER"})
            try:view=self.server.staff_public.projection(self.server.staff_public.scopes[0])
            except Exception:return self.respond(503,public_page("/schedule"),"text/html; charset=utf-8")
            try:page=schedule_page(view,*filters)
            except ValueError:return self._json(400,{"code":"INVALID_FILTER"})
            return self.respond(200,page,"text/html; charset=utf-8")
        if self.path=="/registration":
            if self.server.registration is None:return self.respond(503,layout_unavailable_registration(),"text/html; charset=utf-8")
            try:return self.respond(200,catalog_page(self.server.registration.catalog(),training_only=self.server.training_only),"text/html; charset=utf-8")
            except Exception:return self.respond(503,layout_unavailable_registration(),"text/html; charset=utf-8")
        if self.path=="/robots.txt":
            # Whole development preview remains noindex and disallowed until owner approves production.
            return self.respond(200,b"User-agent: *\nDisallow: /\nDisallow: /staff/\nDisallow: /attendee/\n","text/plain; charset=utf-8")
        if self.path=="/sitemap.xml" or parsed.path=="/search":
            try:
                if self.server.store_root is not None:
                    with LocalStore(StoreConfig(self.server.store_root,"LFC-Website","test")) as store:entries,partial=records(store,self.server.staff_public)
                else:entries,partial=records(None,self.server.staff_public)
                if self.path=="/sitemap.xml":
                    origin=self.server.public_origin
                    return self.respond(200,sitemap(origin,entries),"application/xml; charset=utf-8")
                query=parse_qs(parsed.query,keep_blank_values=True,strict_parsing=True,max_num_fields=1)
                if set(query)-{"q"} or len(query.get("q",[""]))!=1 or len(parsed.query)>600:raise ValueError
                return self.respond(200,search_page(query.get("q",[""])[0],entries,partial),"text/html; charset=utf-8")
            except ValueError:return self._json(400,{"code":"INVALID_SEARCH"})
            except Exception:return self._json(503,{"code":"UNAVAILABLE"})
        if parsed.path=="/vendors" or self.path=="/panels":
            try:
                if parsed.scheme or parsed.netloc or parsed.fragment:raise ValueError("INVALID_FILTER")
                filters=parse_vendor_query(parsed.query) if parsed.path=="/vendors" else ("","")
            except ValueError:return self._json(400,{"code":"INVALID_FILTER"})
            try:
                if self.server.staff_public is None:raise ValueError("Unavailable")
                scope=self.server.staff_public.scopes[0]
                # Confirm current event publication for either list.
                program=self.server.staff_public.projection(scope)
                page=vendor_page(self.server.staff_public.projection(scope,"vendors"),*filters) if parsed.path=="/vendors" else panel_page(program)
                return self.respond(200,page,"text/html; charset=utf-8")
            except Exception:
                return self.respond(503,layout(parsed.path,"Approved listings","<p>Current provider listings unavailable.</p>",status="Listings unavailable"),"text/html; charset=utf-8")
        if self.path=="/news":
            if self.server.staff_public is None or self.server.store_root is None:
                return self.respond(503,layout("/news","News and announcements","<p>Published notices are unavailable.</p>",status="Notices unavailable"),"text/html; charset=utf-8")
            try:
                scope=self.server.staff_public.scopes[0]
                self.server.staff_public.projection(scope)
                with LocalStore(StoreConfig(self.server.store_root,"LFC-Website","test")) as store:
                    return self.respond(200,news_page(store,scope),"text/html; charset=utf-8")
            except Exception:return self.respond(503,layout("/news","News and announcements","<p>Published notices are unavailable.</p>",status="Notices unavailable"),"text/html; charset=utf-8")
        if self.path=="/about":return self.respond(200,organization_page(),"text/html; charset=utf-8")
        content_match=re.fullmatch(r"/public/v1/orgs/([a-f0-9-]{36})/events/([a-f0-9-]{36})/content",self.path)
        if content_match:
            if self.server.store_root is None or self.server.staff_public is None:return self._json(404,{"code":"NOT_FOUND"})
            try:
                scope=Scope(*content_match.groups())
                if scope not in self.server.staff_public.scopes:return self._json(404,{"code":"NOT_FOUND"})
                self.server.staff_public.projection(scope)
                with LocalStore(StoreConfig(self.server.store_root,"LFC-Website","test")) as store:
                    return self._json(200,public_content(store,scope))
            except Exception:return self._json(503,{"code":"UNAVAILABLE"})
        gallery_match=re.fullmatch(r"/events/([a-f0-9-]{36})/([a-f0-9-]{36})/media",self.path)
        if gallery_match:
            if self.server.store_root is None or self.server.staff_public is None:return self._json(404,{"code":"NOT_FOUND"})
            try:
                org,event=gallery_match.groups();scope=Scope(org,event)
                if scope not in self.server.staff_public.scopes:return self._json(404,{"code":"NOT_FOUND"})
                self.server.staff_public.projection(scope)
                with LocalStore(StoreConfig(self.server.store_root,"LFC-Website","test")) as store:
                    items=public_gallery(store,scope)
                cards="".join('<figure><img loading="lazy" src="'+self.path+'/'+item["id"]+'.png" alt="'+html_escape(item["alt_text"],quote=True)+'"><figcaption>'+html_escape(item["title"])+': '+html_escape(item["attribution"])+'</figcaption></figure>' for item in items)
                return self.respond(200,layout(self.path,"Published media",'<section class="cards">'+(cards or "<p>No approved media.</p>")+'</section>'),"text/html; charset=utf-8")
            except Exception:return self._json(503,{"code":"UNAVAILABLE"})
        media_match=re.fullmatch(r"/events/([a-f0-9-]{36})/([a-f0-9-]{36})/media/([a-f0-9-]{36})\.png",self.path)
        if media_match:
            if self.server.store_root is None or self.server.staff_public is None:return self._json(404,{"code":"NOT_FOUND"})
            try:
                org,event,asset=media_match.groups();scope=Scope(org,event)
                if scope not in self.server.staff_public.scopes:return self._json(404,{"code":"NOT_FOUND"})
                self.server.staff_public.projection(scope)
                with LocalStore(StoreConfig(self.server.store_root,"LFC-Website","test")) as store:
                    image=public_media(store,scope,asset)
                if image is None:return self._json(404,{"code":"NOT_FOUND"})
                return self.respond(200,image[0],"image/png")
            except Exception:return self._json(503,{"code":"UNAVAILABLE"})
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

    def attendee_page(self,session,notice=None):
        with session.lock:
            history=self.server.registration.command(session.token,"history",session.bind())
            catalog=self.server.registration.catalog()
            profile=self.server.registration.command(session.token,"profile-current",session.bind())
            if profile.get("profile"):session.profile_id=profile["profile"]["attendee_id"]
            _,current,_=cart_history(history,session.order_id)
            badge_rows=None
            if current is not None and current["state"]=="confirmed":
                try:badge_rows=confirmed_badge_rows(self.server.registration,session,session.order_id)
                except Exception:pass # Hold only badge shortcuts; keep history and receipt link available.
            return account_page(session,history,catalog,profile,notice=notice,local_credentials=self.server.attendee_login is not None,training_only=self.server.training_only,
                                recovery_enabled=getattr(self.server,"attendee_recovery",None) is not None,badge_rows=badge_rows)

    def staff_post(self,section):
        if (not self.server.secure or self.server.staff_sessions is None or self.server.staff_sessions.console is None
            or self.headers.get("Authorization") is not None or len(self.headers.get_all("Cookie",[]))!=1
            or self.headers.get("Origin")!=f"https://127.0.0.1:{self.server.server_port}"):
            return self._json(403,{"code":"DENIED"})
        session=self.server.staff_sessions.get(self.headers.get("Cookie"))
        if session is None:return self._json(403,{"code":"DENIED"})
        fields={}
        try:
            if (len(self.headers.get_all("Content-Length",[]))!=1 or self.headers.get("Transfer-Encoding") is not None
                or self.headers.get("Content-Type")!="application/x-www-form-urlencoded"):raise ValueError
            n=int(self.headers["Content-Length"])
            if not 0<n<=32768:raise ValueError
            raw=self.rfile.read(n)
            if len(raw)!=n:raise ValueError
            values=parse_qs(raw.decode("utf-8"),keep_blank_values=True,strict_parsing=True,max_num_fields=16)
            if any(len(v)!=1 for v in values.values()):raise ValueError
            console=self.server.staff_sessions.console
            context=console.session(session.token,session.scope)
            fields={k:v[0] for k,v in values.items()}
            if section=="operations":
                invoke=invoke_notice if fields.get("command") in NOTICE_COMMANDS else invoke_workboard
                current,notice=invoke(self.server.staff_sessions.client,session,context,fields,self.server.staff_sessions.clock)
                return self.respond(200,staff_dashboard(current,session,context,int(self.server.staff_sessions.clock()),notice),"text/html; charset=utf-8")
            if section not in SECTIONS or not _allowed(section,set(context["scope_hints"])):return self._json(403,{"code":"DENIED"})
            if section=="shifts" and fields.get("command") in SHIFT_COMMANDS:
                if self.command!="POST" or len(self.headers.get_all("Origin",[]))!=1:return self._json(405,{"code":"METHOD_DENIED"})
                current,result=invoke_shift(console,session,context,fields,self.server.staff_sessions.clock)
                return self.respond(200,console_page(session,context,section,result,program_now=int(self.server.staff_sessions.clock()),shift_view=current),"text/html; charset=utf-8")
            if section=="desk" and fields.get("command") in DESK_COMMANDS:
                outcome=invoke_desk(console,session,context,fields,self.server.staff_sessions.clock)
                return self.respond(200,console_page(session,context,section,desk_result=outcome),"text/html; charset=utf-8")
            if section in ("program","vendors") and fields.get("command") in PROGRAM_COMMANDS:
                current,result=invoke_program(console,session,context,section,fields,self.server.staff_sessions.clock)
                return self.respond(200,console_page(session,context,section,result,program_view=current,program_now=int(self.server.staff_sessions.clock())),"text/html; charset=utf-8")
            result=invoke_form(console,session,section,fields)
            management=program_view(console,session,section) if section in ("program","vendors") else None
            shift=shift_view(console,session,context) if section=="shifts" and "staff.shift.read" in context["scope_hints"] else None
            return self.respond(200,console_page(session,context,section,result,program_view=management,program_now=int(self.server.staff_sessions.clock()),shift_view=shift),"text/html; charset=utf-8")
        except ConsoleDenied:return self._json(403,{"code":"DENIED"})
        except ValueError:return self._json(400,{"code":"INVALID_FORM"})
        except NoticeConflict:return self.respond(409,layout("/staff","Current notice not confirmed",'<p>Refresh the <a href="/staff/operations">owning workboard</a> to review current state or reconcile the exact retained reference. Do not create a replacement notice blindly.</p>',realm="staff"),"text/html; charset=utf-8")
        except TaskConflict:return self.respond(409,layout("/staff","Current task changed",'<p>The reviewed task is no longer current. No transition confirmed. <a href="/staff/operations">Refresh the workboard</a> and review again.</p>',realm="staff"),"text/html; charset=utf-8")
        except DeskUnavailable:return self.respond(503,layout("/staff","Exact desk result unavailable","<p>No success inferred. Return to the <a href=\"/staff/console/desk\">registration desk</a> to retry the exact saved replacement.</p>",realm="staff"),"text/html; charset=utf-8")
        except Exception:
            if section=="desk" and fields.get("command")=="desk-refund-request":
                return self.respond(503,layout("/staff","Synthetic refund request result unavailable",'<p>No owning refund state confirmed. Return to the <a href="/staff/console/desk">registration desk</a> and reuse the same saved request reference, payment reference and amount. Do not create a new request to resolve an uncertain response.</p>',realm="staff"),"text/html; charset=utf-8")
            if section=="operations":return self.respond(503,layout("/staff","Owning workboard result unavailable",'<p>No success inferred. <a href="/staff/operations">Refresh current owning workboard</a> and check task state or reconcile the exact retained notice operation.</p>',realm="staff"),"text/html; charset=utf-8")
            if section=="shifts":return self.respond(503,layout("/staff","Owning shift result unavailable",'<p>No success inferred. <a href="/staff/console/shifts">Refresh current shift workspace</a> before another review.</p>',realm="staff"),"text/html; charset=utf-8")
            if section in ("program","vendors"):return self.respond(503,layout("/staff","Owning result unavailable",'<p>No success inferred. Return to the <a href="/staff/console/'+section+'">owning workspace</a> and refresh current state before attempting another action.</p>',realm="staff"),"text/html; charset=utf-8")
            return self.respond(503,layout("/staff","Operation unavailable","<p>Check the current owning provider state before retrying. For registration replacement, return to the <a href=\"/staff/console/desk\">desk</a> and resume exact operation IDs.</p>",realm="staff"),"text/html; charset=utf-8")

    def editor_post(self):
        if (not self.server.secure or self.server.staff_sessions is None or self.server.editorial_browser is None
            or self.headers.get("Authorization") is not None or len(self.headers.get_all("Cookie",[]))!=1
            or self.headers.get("Origin")!=f"https://127.0.0.1:{self.server.server_port}"):
            return self._json(403,{"code":"DENIED"})
        session=self.server.staff_sessions.get(self.headers.get("Cookie"))
        if session is None or session.website_token is None or self.server.staff_sessions.console is None:return self._json(403,{"code":"DENIED"})
        try:
            context=self.server.staff_sessions.console.session(session.token,session.scope)
            if not set(context["scope_hints"])&{"website.content.edit","website.content.publish"}:return self._json(403,{"code":"DENIED"})
            if len(self.headers.get_all("Content-Length",[]))!=1 or self.headers.get("Transfer-Encoding") is not None or len(self.headers.get_all("Content-Type",[]))!=1:raise ValueError
            n=int(self.headers["Content-Length"]);ctype=self.headers["Content-Type"]
            if self.path=="/staff/media-upload":
                if not 0<n<=2*1024*1024+8192 or not re.fullmatch(r"multipart/form-data; boundary=[A-Za-z0-9_-]{1,70}",ctype):raise ValueError
                raw=self.rfile.read(n)
                if len(raw)!=n:raise ValueError
                message=BytesParser(policy=mime_policy).parsebytes(("Content-Type: "+ctype+"\r\nMIME-Version: 1.0\r\n\r\n").encode()+raw)
                if not message.is_multipart() or message.defects:raise ValueError
                parts={}
                for part in message.iter_parts():
                    if part.is_multipart() or part.defects or part.get_content_disposition()!="form-data" or part.get("Content-Transfer-Encoding") not in (None,"binary","8bit"):raise ValueError
                    name=part.get_param("name",header="content-disposition")
                    if name not in ("csrf","asset","file") or name in parts:raise ValueError
                    parts[name]=part
                if set(parts)!={"csrf","asset","file"}:raise ValueError
                csrf=parts["csrf"].get_payload(decode=True).decode("utf-8")
                asset=parts["asset"].get_payload(decode=True).decode("utf-8")
                result=self.server.editorial_browser.upload(session,asset,csrf,parts["file"].get_payload(decode=True),parts["file"].get_content_type())
            else:
                if not 0<n<=65536 or ctype!="application/x-www-form-urlencoded":raise ValueError
                raw=self.rfile.read(n)
                if len(raw)!=n:raise ValueError
                values=parse_qs(raw.decode("utf-8"),keep_blank_values=True,strict_parsing=True,max_num_fields=12)
                if any(len(v)!=1 for v in values.values()):raise ValueError
                fields={k:v[0] for k,v in values.items()};command=fields.pop("command",None)
                result=self.server.editorial_browser.invoke(session,command,fields)
            return self.respond(200,editorial_browser_page(session,context,result),"text/html; charset=utf-8")
        except (EditorialDenied,ConsoleDenied):return self._json(403,{"code":"DENIED"})
        except (ValueError,TypeError,UnicodeError):return self._json(400,{"code":"INVALID_FORM"})
        except Exception:return self._json(503,{"code":"UNAVAILABLE"})

    def do_POST(self):
        if self.command!="POST":return self._json(405,{"code":"METHOD_DENIED"})
        if self.server.attendee_login is not None and self.path in LOCAL_LOGIN_ROUTES:return self.server.attendee_login.post(self)
        if self.path in ("/staff/editorial","/staff/media-upload"):return self.editor_post()
        if self.path=="/staff/logout":
            if (not self.server.secure or self.server.staff_sessions is None or len(self.headers.get_all("Cookie",[]))!=1
                or self.headers.get("Authorization") is not None or self.headers.get("Origin")!=f"https://127.0.0.1:{self.server.server_port}"):
                return self._json(403,{"code":"DENIED"})
            cookie=self.headers.get("Cookie");session=self.server.staff_sessions.get(cookie)
            if session is None:return self._json(403,{"code":"DENIED"})
            try:
                from hmac import compare_digest
                if (len(self.headers.get_all("Content-Length",[]))!=1 or self.headers.get("Transfer-Encoding") is not None or self.headers.get("Content-Type")!="application/x-www-form-urlencoded"):raise ValueError
                n=int(self.headers["Content-Length"])
                if not 0<n<=512:raise ValueError
                raw=self.rfile.read(n)
                if len(raw)!=n:raise ValueError
                fields=parse_qs(raw.decode("utf-8"),strict_parsing=True,max_num_fields=1)
                if set(fields)!={"csrf"} or len(fields["csrf"])!=1 or not compare_digest(fields["csrf"][0],session.csrf):raise ValueError
            except (ValueError,TypeError):return self._json(400,{"code":"INVALID_FORM"})
            self.server.staff_sessions.revoke(cookie.split("=",1)[1])
            return self.respond(200,restricted_page("/staff"),"text/html; charset=utf-8",clear_staff=True)
        if self.path=="/staff/operations":
            if self.command!="POST" or len(self.headers.get_all("Origin",[]))!=1:return self._json(405,{"code":"METHOD_DENIED"})
            return self.staff_post("operations")
        staff_route=re.fullmatch(r"/staff/console/([a-z-]{1,30})",self.path)
        if staff_route and staff_route.group(1)!="operations":return self.staff_post(staff_route.group(1))
        route=re.fullmatch(r"/attendee/(profile|profile-change|consent|privacy|reserve|cart-recover|cart-remove|checkout|test-payment|badge|order-badge|order-cancel|new-cart|logout)",self.path)
        if not route:return self._json(405,{"code":"METHOD_DENIED"})
        if (self.command!="POST" or self.server.attendee_sessions is None or len(self.headers.get_all("Cookie",[]))!=1
            or not self.server.attendee_request_allowed(self,post=True)):
            return self._json(403,{"code":"DENIED"})
        cookie=self.headers.get("Cookie");session=self.server.attendee_sessions.get(cookie,peer=self.client_address[0])
        if session is None:return self._json(403,{"code":"DENIED"})
        try:
            if (len(self.headers.get_all("Content-Length",[]))!=1 or self.headers.get("Transfer-Encoding") is not None
                or self.headers.get("Content-Type")!="application/x-www-form-urlencoded"):raise ValueError
            n=int(self.headers["Content-Length"])
            if not 0<n<=8192:raise ValueError
            raw=self.rfile.read(n)
            if len(raw)!=n:raise ValueError
            fields=parse_qs(raw.decode("utf-8"),keep_blank_values=True,strict_parsing=True,max_num_fields=8)
            if any(len(v)!=1 for v in fields.values()):raise ValueError
            action=route.group(1)
            if self.server.training_only and action=="reserve":
                tier=fields.get("tier_id",[])
                if len(tier)!=1 or not any(row["tier_id"]==tier[0] and row["price_minor"]==0 for row in self.server.registration.catalog()["tiers"]):raise ValueError("FREE_TRAINING_TIER_REQUIRED")
            result=dispatch(self.server.registration,session,action,{k:v[0] for k,v in fields.items()})
        except ValueError:return self._json(400,{"code":"INVALID_FORM"})
        except Exception:return self.respond(503,layout("/attendee","Request outcome unavailable","<p>Do not assume the transaction succeeded. Reload your Registration history before retrying.</p>",realm="attendee"),"text/html; charset=utf-8")
        if route.group(1)=="logout":
            self.server.attendee_sessions.close(cookie,session,peer=self.client_address[0])
            if self.server.attendee_login is not None:return self.server.attendee_login.redirect(self,"/attendee/signin",clear=True)
            return self.respond(200,restricted_page("/attendee"),"text/html; charset=utf-8",clear_attendee=True)
        try:
            page=badge_page(result,training_only=self.server.training_only) if route.group(1) in ("badge","order-badge") and result!=CART_CHANGED else self.attendee_page(session,result)
            return self.respond(200,page,"text/html; charset=utf-8")
        except Exception:return self.respond(503,layout("/attendee","Request outcome unavailable","<p>Reload your Registration history before retrying.</p>",realm="attendee"),"text/html; charset=utf-8")
    do_PUT=do_DELETE=do_PATCH=do_HEAD=do_POST
    def send_error(self,code,message=None,explain=None):self._json(code,{"code":"REQUEST_DENIED"})
