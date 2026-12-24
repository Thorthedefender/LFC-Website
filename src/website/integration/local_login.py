"""Explicit isolated synthetic account forms; browser never receives issuer bearer."""
from hmac import compare_digest
from html import escape
from time import monotonic
from urllib.parse import parse_qs
import re,secrets
from lfc_foundation.security import SecretValue
from .attendee_sessions import AttendeeSessions,COOKIE
from .local_credentials import LocalCredentialClient
from ..presentation.pages import layout

ROUTES=("/attendee/signin","/attendee/create","/attendee/password")
_TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")
DENIED={"code":"DENIED"}


def _pass_control(id_,label):
    return ('<button type="button" class="password-toggle" hidden data-password-toggle aria-pressed="false" aria-controls="'+id_+
            '" data-password-label="'+label+'">Show '+label+'</button>')


def _secret(value):
    if type(value) is not str:raise ValueError("INVALID_CREDENTIAL")
    return SecretValue(value.encode("utf-8"))


class LocalAttendeeLogin:
    def __init__(self,sessions,credentials,*,profile,clock=monotonic):
        if (profile!="test" or type(sessions) is not AttendeeSessions or type(credentials) is not LocalCredentialClient
                or sessions.credentials is not credentials):
            raise ValueError("TEST_LOCAL_ACCOUNTS_REQUIRED")
        self.sessions,self.credentials,self.clock=sessions,credentials,clock
        self.forms={}

    def form_nonce(self,path,*,peer=None):
        peer=self.sessions.peer_key(peer)
        now=self.clock()
        self.forms={k:v for k,v in self.forms.items() if now<v[1]}
        if len(self.forms)>=128:raise ValueError("LOGIN_FORM_LIMIT")
        nonce=secrets.token_urlsafe(32)
        self.forms[nonce]=(path,now+120,peer)
        return nonce

    def consume(self,path,nonce,*,peer=None):
        try:peer=self.sessions.peer_key(peer)
        except ValueError:return False
        if type(nonce) is not str or not _TOKEN.fullmatch(nonce):return False
        row=self.forms.get(nonce)
        if row is None or row[0]!=path or row[2]!=peer or self.clock()>=row[1]:return False
        self.forms.pop(nonce)
        return True

    def form(self,path,notice=None,session=None,*,training_only=False,peer=None,recovery_enabled=False):
        if path=="/attendee/password":
            if session is None:raise ValueError("SESSION_REQUIRED")
            body=('<form class="local-account-form" method="post" action="/attendee/password"><input type="hidden" name="csrf" value="'+escape(session.csrf,quote=True)+'">'
                  '<label for="current">Current test passphrase</label><input id="current" name="current" type="password" required autocomplete="current-password" minlength="15" maxlength="128">'+_pass_control("current","current passphrase")+
                  '<label for="new">New test passphrase</label><input id="new" name="password" type="password" required autocomplete="new-password" minlength="15" maxlength="128">'+_pass_control("new","new passphrase")+
                  '<label for="confirm">Confirm new passphrase</label><input id="confirm" name="confirm" type="password" required autocomplete="new-password" minlength="15" maxlength="128">'+_pass_control("confirm","confirmation passphrase")+
                  '<button class="button" type="submit">Change test passphrase</button></form><a href="/attendee">Back to account</a>')
            title="Change test passphrase"
        else:
            create=path=="/attendee/create"
            title="Create synthetic attendee account" if create else "Attendee test sign-in"
            nonce=self.form_nonce(path,peer=peer)
            body=('<form class="local-account-form" method="post" action="'+path+'"><input type="hidden" name="csrf" value="'+escape(nonce,quote=True)+'">'
                  '<label for="handle">Synthetic account handle</label><input id="handle" name="handle" required maxlength="37" placeholder="test-yourhandle" autocomplete="username" autocapitalize="none" spellcheck="false" aria-describedby="handle-help"><p id="handle-help" class="form-help">Use a test- handle, not real contact information.</p>'
                  '<label for="password">Test passphrase</label><input id="password" name="password" type="password" required minlength="15" maxlength="128" autocomplete="'+("new-password" if create else "current-password")+'" aria-describedby="passphrase-help"><p id="passphrase-help" class="form-help">Use 15–128 characters.</p>'+_pass_control("password","passphrase"))
            if create:body+='<label for="confirm">Confirm test passphrase</label><input id="confirm" name="confirm" type="password" required autocomplete="new-password" minlength="15" maxlength="128">'+_pass_control("confirm","confirmation passphrase")
            body+='<button class="button" type="submit">'+("Create test account" if create else "Sign in to test account")+'</button></form>'
            body+=('<a href="/attendee/signin">Already have a test account? Sign in</a>' if create else '<a href="/attendee/create">Create a test account</a>')
            if not create and recovery_enabled:body+='<p><a href="/attendee/recover">Recover using your saved code</a></p>'
        return layout(path,title,'<p class="notice">Synthetic test only. Use a test- handle and a new synthetic passphrase, never real personal information or a real password.</p>'+body,realm="attendee",status=notice,training_only=training_only)

    @staticmethod
    def _local(handler,*,post=False):
        return handler.server.attendee_request_allowed(handler,post=post)

    @staticmethod
    def redirect(handler,path,*,cookie=None,clear=False):
        if path not in ("/attendee","/attendee/signin"):raise ValueError("LOGIN_REDIRECT_DENIED")
        handler.send_response(303);handler.send_header("Location",path)
        if cookie is not None:handler.send_header("Set-Cookie",cookie)
        if clear:handler.send_header("Set-Cookie",COOKIE+"=; Secure; HttpOnly; SameSite=Strict; Path=/attendee; Max-Age=0")
        handler.send_header("Cache-Control","no-store");handler.send_header("Referrer-Policy","same-origin")
        handler.send_header("Content-Length","0");handler.send_header("Connection","close")
        handler.end_headers();handler.close_connection=True

    def get(self,handler):
        if not self._local(handler):return handler._json(403,DENIED)
        path=handler.path;cookie=handler.headers.get("Cookie")
        session=self.sessions.get(cookie,peer=handler.client_address[0])
        if path=="/attendee/password" and session is None:return self.redirect(handler,"/attendee/signin",clear=cookie is not None)
        if path!="/attendee/password" and session is not None:return self.redirect(handler,"/attendee")
        try:page=self.form(path,session=session,training_only=handler.server.training_only,peer=handler.client_address[0],recovery_enabled=getattr(handler.server,"attendee_recovery",None) is not None)
        except ValueError:return handler._json(503,{"code":"UNAVAILABLE"})
        return handler.respond(200,page,"text/html; charset=utf-8",clear_attendee=cookie is not None and session is None)

    @staticmethod
    def _fields(handler):
        h=handler.headers
        if h.get_all("Content-Type")!=["application/x-www-form-urlencoded"] or len(h.get_all("Content-Length",[]))!=1:raise ValueError
        length=h["Content-Length"]
        if not re.fullmatch(r"[0-9]{1,4}",length) or not 1<=int(length)<=4096:raise ValueError
        data=handler.rfile.read(int(length))
        if len(data)!=int(length):raise ValueError
        fields=parse_qs(data.decode("utf-8"),keep_blank_values=True,strict_parsing=True,max_num_fields=4,errors="strict")
        if any(len(v)!=1 for v in fields.values()):raise ValueError
        return {k:v[0] for k,v in fields.items()}

    def post(self,handler):
        if not self._local(handler,post=True):return handler._json(403,DENIED)
        path=handler.path;cookie=handler.headers.get("Cookie")
        session=self.sessions.get(cookie,peer=handler.client_address[0])
        try:fields=self._fields(handler)
        except (ValueError,OSError):return handler._json(400,{"code":"INVALID_FORM"})
        if path=="/attendee/password":
            if session is None or set(fields)!={"csrf","current","password","confirm"} or not _TOKEN.fullmatch(fields["csrf"]) or not compare_digest(fields["csrf"],session.csrf):
                return handler._json(403,DENIED)
            if fields["password"]!=fields["confirm"]:return handler.respond(400,self.form(path,"Passphrases did not match.",session,training_only=handler.server.training_only,peer=handler.client_address[0],recovery_enabled=getattr(handler.server,"attendee_recovery",None) is not None),"text/html; charset=utf-8")
            try:
                self.credentials.change_password(session.token,_secret(fields["current"]),_secret(fields["password"]))
            except Exception:
                return handler.respond(403,self.form(path,"Change not confirmed. Verify before retrying.",session,training_only=handler.server.training_only,peer=handler.client_address[0],recovery_enabled=getattr(handler.server,"attendee_recovery",None) is not None),"text/html; charset=utf-8")
            self.sessions.close(cookie,session,peer=handler.client_address[0])
            return self.redirect(handler,"/attendee/signin",clear=True)
        if cookie is not None:return self.redirect(handler,"/attendee" if session else "/attendee/signin",clear=session is None)
        create=path=="/attendee/create"
        expected={"csrf","handle","password"}|({"confirm"} if create else set())
        if set(fields)!=expected or not self.consume(path,fields["csrf"],peer=handler.client_address[0]):return handler._json(403,DENIED)
        if create and fields["password"]!=fields["confirm"]:
            return handler.respond(400,self.form(path,"Passphrases did not match.",training_only=handler.server.training_only,peer=handler.client_address[0],recovery_enabled=getattr(handler.server,"attendee_recovery",None) is not None),"text/html; charset=utf-8")
        token=None
        try:
            password=_secret(fields["password"])
            if create:
                self.credentials.create(fields["handle"],password)
                return handler.respond(200,self.form("/attendee/signin","Synthetic account created. Sign in.",training_only=handler.server.training_only,peer=handler.client_address[0],recovery_enabled=getattr(handler.server,"attendee_recovery",None) is not None),"text/html; charset=utf-8")
            token=self.credentials.login(fields["handle"],password)
            secret=self.sessions.open(token,peer=handler.client_address[0])
            return self.redirect(handler,"/attendee",cookie=self.sessions.cookie(secret))
        except Exception:
            if token is not None:
                try:self.credentials.logout(token)
                except Exception:pass
            try:page=self.form(path,"Account request not confirmed. Check your test handle and passphrase.",training_only=handler.server.training_only,peer=handler.client_address[0],recovery_enabled=getattr(handler.server,"attendee_recovery",None) is not None)
            except ValueError:return handler._json(503,{"code":"UNAVAILABLE"})
            return handler.respond(403,page,"text/html; charset=utf-8")
