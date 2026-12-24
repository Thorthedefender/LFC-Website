"""Explicit invited synthetic Staff sign-in and self-account forms."""
from hmac import compare_digest
from html import escape
from time import monotonic
from urllib.parse import parse_qs
import re,secrets
from lfc_foundation.security import SecretValue
from .staff_account_sessions import StaffAccountSessions,COOKIE
from .staff_account_client import TOKEN
from .local_login import _pass_control
from ..presentation.pages import layout

GETS=frozenset(("/staff","/staff/signin","/staff/password"))
POSTS=frozenset(("/staff/signin","/staff/password","/staff/logout"))
DENIED={"code":"DENIED"}
ROLE_LABEL={"volunteer":"Volunteer","registration-desk":"Registration desk","badge-operator":"Badge operator"}


def _secret(value):return SecretValue(value.encode("utf-8"))


class StaffAccountLogin:
    def __init__(self,sessions,*,profile,clock=monotonic):
        if profile!="test" or type(sessions) is not StaffAccountSessions:raise ValueError("TEST_STAFF_ACCOUNT_REQUIRED")
        self.sessions,self.clock=sessions,clock
        self.forms={}

    def nonce(self,peer):
        peer=self.sessions.peer_key(peer);now=self.clock()
        self.forms={k:v for k,v in self.forms.items() if now<v[1]}
        if len(self.forms)>=128:raise ValueError("STAFF_FORM_LIMIT")
        value=secrets.token_urlsafe(32);self.forms[value]=(peer,now+120);return value

    def consume(self,nonce,peer):
        if type(nonce) is not str or not TOKEN.fullmatch(nonce):return False
        row=self.forms.get(nonce)
        if row is None or row[0]!=self.sessions.peer_key(peer) or self.clock()>=row[1]:return False
        self.forms.pop(nonce);return True

    @staticmethod
    def redirect(handler,path,*,cookie=None,clear=False):
        if path not in ("/staff","/staff/signin"):raise ValueError("STAFF_REDIRECT_DENIED")
        handler.send_response(303);handler.send_header("Location",path)
        if cookie is not None:handler.send_header("Set-Cookie",cookie)
        if clear:handler.send_header("Set-Cookie",COOKIE+"=; Secure; HttpOnly; SameSite=Strict; Path=/staff; Max-Age=0")
        handler.send_header("Cache-Control","no-store");handler.send_header("Referrer-Policy","same-origin")
        handler.send_header("Content-Length","0");handler.send_header("Connection","close")
        handler.end_headers();handler.close_connection=True

    @staticmethod
    def _fields(handler):
        h=handler.headers
        if h.get_all("Content-Type")!=["application/x-www-form-urlencoded"] or len(h.get_all("Content-Length",[]))!=1:raise ValueError()
        length=h["Content-Length"]
        if not re.fullmatch(r"[0-9]{1,4}",length) or not 1<=int(length)<=4096:raise ValueError()
        raw=handler.rfile.read(int(length))
        if len(raw)!=int(length):raise ValueError()
        fields=parse_qs(raw.decode("utf-8"),keep_blank_values=True,strict_parsing=True,max_num_fields=5,errors="strict")
        if any(len(v)!=1 for v in fields.values()):raise ValueError()
        return {k:v[0] for k,v in fields.items()}

    def page(self,path,*,peer,session=None,context=None,notice=None,recovery_enabled=False):
        nav='<p><a href="/">Training home</a> · <a href="/staff">Staff account</a></p>'
        help_text='<p class="notice">Invited synthetic Staff accounts only. Never use real credentials. Enrollment takes place at the local TEST operator terminal.</p>'
        if path=="/staff/signin":
            title="Staff test sign-in"
            body=('<form class="local-account-form" method="post" action="/staff/signin"><input type="hidden" name="csrf" value="'+self.nonce(peer)+'">'
                  '<label for="handle">Invited test handle</label><input id="handle" name="handle" required maxlength="37" autocomplete="username" autocapitalize="none" spellcheck="false">'
                  '<label for="password">Test passphrase</label><input id="password" name="password" type="password" required minlength="15" maxlength="128" autocomplete="current-password">'+_pass_control("password","passphrase")+
                  '<label for="otp">Current authenticator code</label><input id="otp" name="otp" required inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6">'
                  '<button class="button" type="submit">Sign in to Staff account</button></form>')
        elif path=="/staff/password":
            if session is None:raise ValueError("STAFF_SESSION_REQUIRED")
            title="Change Staff test passphrase"
            body=('<form class="local-account-form" method="post" action="/staff/password"><input type="hidden" name="csrf" value="'+session.csrf+'">'
                  '<label for="current">Current test passphrase</label><input id="current" name="current" type="password" required minlength="15" maxlength="128" autocomplete="current-password">'+_pass_control("current","current passphrase")+
                  '<label for="new">New test passphrase</label><input id="new" name="password" type="password" required minlength="15" maxlength="128" autocomplete="new-password">'+_pass_control("new","new passphrase")+
                  '<label for="confirm">Confirm new passphrase</label><input id="confirm" name="confirm" type="password" required minlength="15" maxlength="128" autocomplete="new-password">'+_pass_control("confirm","confirmation passphrase")+
                  '<label for="otp">Fresh authenticator code</label><input id="otp" name="otp" required inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6">'
                  '<button class="button" type="submit">Change test passphrase</button></form>')
        else:
            if session is None or context is None:raise ValueError("STAFF_SESSION_REQUIRED")
            title="Staff test account"
            body=('<section class="tile"><h2>My account</h2><dl><dt>Handle</dt><dd>'+escape(context["handle"])+'</dd><dt>Current role</dt><dd>'+ROLE_LABEL[context["role"]]+
                  '</dd></dl><p>Role is verified by Staff-System. This training page has account management only; no administrative or operations authority.</p>'
                  '<a href="/staff/password">Change test passphrase</a></section><form method="post" action="/staff/logout"><input type="hidden" name="csrf" value="'+session.csrf+'"><button class="button" type="submit">Sign out</button></form>')
        if recovery_enabled and path=="/staff/signin":body+='<p><a href="/staff/recover">Recover using your saved Staff code</a></p>'
        if recovery_enabled and path=="/staff":body+='<p><a href="/staff/recovery-code">Prepare Staff recovery code</a></p>'
        return layout(path,title,help_text+nav+body,realm="staff",status=notice,training_only=True,training_staff=True)

    def get(self,handler):
        if not handler.server.attendee_request_allowed(handler):return handler._json(403,DENIED)
        path=handler.path;peer=handler.client_address[0];cookie=handler.headers.get("Cookie")
        value=self.sessions.get(cookie,peer=peer)
        if path=="/staff/signin" and value is not None:return self.redirect(handler,"/staff")
        if path!="/staff/signin" and value is None:return self.redirect(handler,"/staff/signin",clear=cookie is not None)
        if path=="/staff/signin" and cookie is not None and value is None:return self.redirect(handler,"/staff/signin",clear=True)
        try:page=self.page(path,peer=peer,session=value[0] if value else None,context=value[1] if value else None,recovery_enabled=getattr(handler.server,"staff_recovery",None) is not None)
        except ValueError:return handler._json(503,{"code":"UNAVAILABLE"})
        return handler.respond(200,page,"text/html; charset=utf-8")

    def post(self,handler):
        if not handler.server.attendee_request_allowed(handler,post=True):return handler._json(403,DENIED)
        path=handler.path;peer=handler.client_address[0];cookie=handler.headers.get("Cookie")
        try:fields=self._fields(handler)
        except (ValueError,OSError):return handler._json(400,{"code":"INVALID_FORM"})
        value=self.sessions.get(cookie,peer=peer)
        if path=="/staff/signin":
            if cookie is not None:return self.redirect(handler,"/staff" if value else "/staff/signin",clear=value is None)
            if set(fields)!={"csrf","handle","password","otp"} or not self.consume(fields["csrf"],peer):return handler._json(403,DENIED)
            token=None
            try:
                token=self.sessions.client.login(fields["handle"],_secret(fields["password"]),_secret(fields["otp"]))
                secret=self.sessions.open(token,peer=peer)
                return self.redirect(handler,"/staff",cookie=self.sessions.cookie(secret))
            except Exception:
                if token is not None:
                    try:self.sessions.client.logout(token)
                    except Exception:pass
                try:page=self.page(path,peer=peer,notice="Sign-in was not confirmed. Check your invited test account and current authenticator code.",recovery_enabled=getattr(handler.server,"staff_recovery",None) is not None)
                except ValueError:return handler._json(503,{"code":"UNAVAILABLE"})
                return handler.respond(403,page,"text/html; charset=utf-8")
        if value is None:return handler._json(403,DENIED)
        session,context=value
        expected={"csrf"} if path=="/staff/logout" else {"csrf","current","password","confirm","otp"}
        if set(fields)!=expected or not TOKEN.fullmatch(fields["csrf"]) or not compare_digest(fields["csrf"],session.csrf):
            return handler._json(403,DENIED)
        if path=="/staff/logout":
            self.sessions.close(cookie,session,peer=peer)
            return self.redirect(handler,"/staff/signin",clear=True)
        if fields["password"]!=fields["confirm"]:
            return handler.respond(400,self.page(path,peer=peer,session=session,context=context,notice="Passphrases did not match."),"text/html; charset=utf-8")
        try:self.sessions.client.change_password(session.token,_secret(fields["current"]),_secret(fields["password"]),_secret(fields["otp"]))
        except Exception:
            # Unknown mutation outcome is a fresh sign-in boundary.
            self.sessions.close(cookie,session,peer=peer)
            try:page=self.page("/staff/signin",peer=peer,notice="Change not confirmed. Sign in with the applicable passphrase before retrying.",recovery_enabled=getattr(handler.server,"staff_recovery",None) is not None)
            except ValueError:return self.redirect(handler,"/staff/signin",clear=True)
            return handler.respond(403,page,"text/html; charset=utf-8",clear_staff_account=True)
        self.sessions.close(cookie,session,peer=peer)
        return self.redirect(handler,"/staff/signin",clear=True)
