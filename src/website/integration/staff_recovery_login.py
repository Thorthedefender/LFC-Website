"""Explicit private TEST Staff recovery forms; existing authenticator required."""
from hmac import compare_digest
from html import escape
from time import monotonic
from urllib.parse import parse_qs
import re,secrets
from lfc_foundation.security import SecretValue
from .staff_account_login import StaffAccountLogin
from .staff_account_client import TOKEN
from .staff_recovery_client import StaffRecoveryClient
from .local_login import _pass_control
from ..presentation.pages import layout

ISSUE="/staff/recovery-code"
RECOVER="/staff/recover"
ROUTES=frozenset((ISSUE,RECOVER))
DENIED={"code":"DENIED"}


def _secret(value):return SecretValue(value.encode("utf-8"))


class StaffRecoveryLogin:
    def __init__(self,login,client,*,profile,clock=monotonic):
        if profile!="test" or type(login) is not StaffAccountLogin or type(client) is not StaffRecoveryClient:
            raise ValueError("EXPLICIT_PRIVATE_STAFF_RECOVERY_REQUIRED")
        self.login,self.client,self.clock=login,client,clock
        self.forms={}

    def nonce(self,path,peer):
        key=self.login.sessions.peer_key(peer);now=self.clock()
        self.forms={k:v for k,v in self.forms.items() if now<v[2]}
        if path not in ROUTES or len(self.forms)>=128:raise ValueError("STAFF_RECOVERY_FORM_DENIED")
        value=secrets.token_urlsafe(32);self.forms[value]=(path,key,now+120);return value

    def consume(self,path,nonce,peer):
        if type(nonce) is not str or not TOKEN.fullmatch(nonce):return False
        row=self.forms.get(nonce)
        if row is None or row[:2]!=(path,self.login.sessions.peer_key(peer)) or self.clock()>=row[2]:return False
        self.forms.pop(nonce);return True

    def page(self,path,peer,session=None,notice=None):
        hidden='<input type="hidden" name="nonce" value="'+self.nonce(path,peer)+'">'
        otp='<label for="otp">Fresh authenticator code</label><input id="otp" name="otp" required inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6">'
        if path==ISSUE:
            if session is None:raise ValueError("STAFF_RECOVERY_SESSION_REQUIRED")
            title="Prepare Staff recovery code"
            body=('<p>Use your current test passphrase and a fresh existing authenticator code. A new recovery code replaces the previous one and works once for up to 24 hours while your Staff account remains eligible.</p>'
                  '<form class="local-account-form" method="post" action="'+ISSUE+'">'+hidden+
                  '<input type="hidden" name="csrf" value="'+escape(session.csrf,quote=True)+'">'
                  '<label for="current">Current test passphrase</label><input id="current" name="current" type="password" required minlength="15" maxlength="128" autocomplete="current-password">'+_pass_control("current","passphrase")+otp+
                  '<button class="button" type="submit">Create Staff recovery code</button></form><a href="/staff">Back to Staff account</a>')
        else:
            title="Recover Staff test account"
            body=('<p>Use the saved website Staff recovery code and your existing authenticator. This changes the test passphrase only, signs out other sessions and never replaces MFA or changes roles.</p>'
                  '<form class="local-account-form" method="post" action="'+RECOVER+'">'+hidden+
                  '<label for="handle">Invited test handle</label><input id="handle" name="handle" required maxlength="37" autocomplete="username" autocapitalize="none" spellcheck="false">'
                  '<label for="recovery-code">Saved Staff recovery code</label><input id="recovery-code" name="code" required type="password" maxlength="43" minlength="43" autocomplete="off" autocapitalize="none" spellcheck="false">'+_pass_control("recovery-code","recovery code")+
                  '<label for="password">New test passphrase</label><input id="password" name="password" type="password" required minlength="15" maxlength="128" autocomplete="new-password">'+_pass_control("password","new passphrase")+
                  '<label for="confirm">Confirm test passphrase</label><input id="confirm" name="confirm" type="password" required minlength="15" maxlength="128" autocomplete="new-password">'+_pass_control("confirm","confirmation passphrase")+otp+
                  '<button class="button" type="submit">Recover Staff account and sign in again</button></form><a href="/staff/signin">Back to sign-in</a>')
        return layout(path,title,body,realm="staff",status=notice,training_only=True,training_staff=True)

    @staticmethod
    def _fields(handler):
        h=handler.headers
        if h.get_all("Content-Type")!=["application/x-www-form-urlencoded"] or len(h.get_all("Content-Length",[]))!=1:raise ValueError()
        size=h["Content-Length"]
        if not re.fullmatch(r"[0-9]{1,4}",size) or not 1<=int(size)<=4096:raise ValueError()
        raw=handler.rfile.read(int(size))
        if len(raw)!=int(size):raise ValueError()
        fields=parse_qs(raw.decode("utf-8"),keep_blank_values=True,strict_parsing=True,max_num_fields=6,errors="strict")
        if any(len(v)!=1 for v in fields.values()):raise ValueError()
        return {k:v[0] for k,v in fields.items()}

    def get(self,handler):
        if not handler.server.attendee_request_allowed(handler):return handler._json(403,DENIED)
        path=handler.path;peer=handler.client_address[0];cookie=handler.headers.get("Cookie")
        value=self.login.sessions.get(cookie,peer=peer);session=value[0] if value else None
        if path==ISSUE and session is None:return self.login.redirect(handler,"/staff/signin",clear=cookie is not None)
        if path==RECOVER and cookie is not None:return self.login.redirect(handler,"/staff" if session else "/staff/signin",clear=session is None)
        try:page=self.page(path,peer,session)
        except ValueError:return handler._json(503,{"code":"UNAVAILABLE"})
        return handler.respond(200,page,"text/html; charset=utf-8")

    def post(self,handler):
        if not handler.server.attendee_request_allowed(handler,post=True):return handler._json(403,DENIED)
        path=handler.path;peer=handler.client_address[0];cookie=handler.headers.get("Cookie")
        value=self.login.sessions.get(cookie,peer=peer);session=value[0] if value else None
        try:fields=self._fields(handler)
        except (ValueError,OSError):return handler._json(400,{"code":"INVALID_FORM"})
        expected={"nonce","csrf","current","otp"} if path==ISSUE else {"nonce","handle","code","password","confirm","otp"}
        if (set(fields)!=expected or not self.consume(path,fields["nonce"],peer)
                or (path==ISSUE and (session is None or not TOKEN.fullmatch(fields["csrf"]) or not compare_digest(fields["csrf"],session.csrf)))
                or (path==RECOVER and cookie is not None)):return handler._json(403,DENIED)
        try:
            if path==ISSUE:
                code=self.client.issue(session.token,_secret(fields["current"]),_secret(fields["otp"])).reveal_text()
                page=layout(path,"Save your one-use Staff recovery code",
                    '<p>Copy or securely write down this code now. It is shown only in this response. Keep it offline and private; your existing authenticator is still required.</p>'
                    '<label for="issued-code">Staff recovery code (up to 24 hours)</label><input id="issued-code" readonly autocomplete="off" spellcheck="false" value="'+escape(code,quote=True)+'">'
                    '<a href="/staff">Back to Staff account</a>',realm="staff",training_only=True,training_staff=True)
                return handler.respond(200,page,"text/html; charset=utf-8")
            if fields["password"]!=fields["confirm"]:
                return handler.respond(400,self.page(path,peer,notice="Passphrases did not match."),"text/html; charset=utf-8")
            self.client.recover(fields["handle"],_secret(fields["code"]),_secret(fields["password"]),_secret(fields["otp"]))
            return handler.respond(200,self.login.page("/staff/signin",peer=peer,notice="Recovery completed. Sign in with your new test passphrase and current authenticator.",recovery_enabled=True),"text/html; charset=utf-8")
        except Exception:
            try:page=self.page(path,peer,session,notice="Request not confirmed. Verify the invited test account, existing authenticator and saved code or passphrase before retrying.")
            except ValueError:return handler._json(503,{"code":"UNAVAILABLE"})
            return handler.respond(403,page,"text/html; charset=utf-8")
