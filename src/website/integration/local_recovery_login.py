"""Explicit private TEST attendee recovery forms; code appears once in POST body."""
from hmac import compare_digest
from html import escape
from urllib.parse import parse_qs
import re
from lfc_foundation.security import SecretValue
from .local_login import LocalAttendeeLogin,_pass_control
from .local_recovery_client import LocalRecoveryClient,TOKEN
from ..presentation.pages import layout

ISSUE="/attendee/recovery-code"
RECOVER="/attendee/recover"
ROUTES=frozenset((ISSUE,RECOVER))
DENIED={"code":"DENIED"}


def _secret(value):return SecretValue(value.encode("utf-8"))


class LocalRecoveryLogin:
    def __init__(self,login,client,*,profile):
        if profile!="test" or type(login) is not LocalAttendeeLogin or not login.sessions.require_peer or type(client) is not LocalRecoveryClient:
            raise ValueError("EXPLICIT_PRIVATE_RECOVERY_REQUIRED")
        self.login,self.client=login,client

    def page(self,path,peer,session=None,notice=None):
        nonce=self.login.form_nonce(path,peer=peer)
        hidden='<input type="hidden" name="nonce" value="'+nonce+'">'
        if path==ISSUE:
            if session is None:raise ValueError("RECOVERY_SESSION_REQUIRED")
            title="Prepare a recovery code"
            body=('<p>Creating a new code replaces your old one. Keep it private, offline and separate from your passphrase. '
                  'It works once on this website account for up to seven days.</p><form class="local-account-form" method="post" action="'+ISSUE+'">'+hidden+
                  '<input type="hidden" name="csrf" value="'+escape(session.csrf,quote=True)+'">'
                  '<label for="current">Current test passphrase</label><input id="current" name="current" type="password" required minlength="15" maxlength="128" autocomplete="current-password">'+_pass_control("current","passphrase")+
                  '<button class="button" type="submit">Create recovery code</button></form><a href="/attendee">Back to account</a>')
        else:
            title="Recover test attendee account"
            body=('<p>Use the offline one-use code saved from this website account. A successful recovery signs out every existing account session.</p>'
                  '<form class="local-account-form" method="post" action="'+RECOVER+'">'+hidden+
                  '<label for="handle">Synthetic account handle</label><input id="handle" name="handle" required maxlength="37" autocomplete="username" autocapitalize="none" spellcheck="false">'
                  '<label for="recovery-code">Saved recovery code</label><input id="recovery-code" name="code" required type="password" maxlength="43" minlength="43" autocomplete="off" autocapitalize="none" spellcheck="false">'+_pass_control("recovery-code","recovery code")+
                  '<label for="password">New test passphrase</label><input id="password" name="password" type="password" required minlength="15" maxlength="128" autocomplete="new-password">'+_pass_control("password","new passphrase")+
                  '<label for="confirm">Confirm test passphrase</label><input id="confirm" name="confirm" type="password" required minlength="15" maxlength="128" autocomplete="new-password">'+_pass_control("confirm","confirmation passphrase")+
                  '<button class="button" type="submit">Recover and sign in again</button></form><a href="/attendee/signin">Back to sign in</a>')
        return layout(path,title,'<p class="notice">Synthetic TEST only. Never enter real credentials.</p>'+body,realm="attendee",status=notice,training_only=True)

    @staticmethod
    def _fields(handler):
        h=handler.headers
        if h.get_all("Content-Type")!=["application/x-www-form-urlencoded"] or len(h.get_all("Content-Length",[]))!=1:raise ValueError()
        size=h["Content-Length"]
        if not re.fullmatch(r"[0-9]{1,4}",size) or not 1<=int(size)<=4096:raise ValueError()
        raw=handler.rfile.read(int(size))
        if len(raw)!=int(size):raise ValueError()
        fields=parse_qs(raw.decode("utf-8"),keep_blank_values=True,strict_parsing=True,max_num_fields=5,errors="strict")
        if any(len(v)!=1 for v in fields.values()):raise ValueError()
        return {k:v[0] for k,v in fields.items()}

    def get(self,handler):
        if not handler.server.attendee_request_allowed(handler):return handler._json(403,DENIED)
        path=handler.path;peer=handler.client_address[0];cookie=handler.headers.get("Cookie")
        session=self.login.sessions.get(cookie,peer=peer)
        if path==ISSUE and session is None:return self.login.redirect(handler,"/attendee/signin",clear=cookie is not None)
        if path==RECOVER and cookie is not None:return self.login.redirect(handler,"/attendee" if session else "/attendee/signin",clear=session is None)
        try:page=self.page(path,peer,session)
        except ValueError:return handler._json(503,{"code":"UNAVAILABLE"})
        return handler.respond(200,page,"text/html; charset=utf-8")

    def post(self,handler):
        if not handler.server.attendee_request_allowed(handler,post=True):return handler._json(403,DENIED)
        path=handler.path;peer=handler.client_address[0];cookie=handler.headers.get("Cookie")
        session=self.login.sessions.get(cookie,peer=peer)
        try:fields=self._fields(handler)
        except (ValueError,OSError):return handler._json(400,{"code":"INVALID_FORM"})
        expected={"nonce","csrf","current"} if path==ISSUE else {"nonce","handle","code","password","confirm"}
        if (set(fields)!=expected or not self.login.consume(path,fields["nonce"],peer=peer)
                or (path==ISSUE and (session is None or not TOKEN.fullmatch(fields["csrf"]) or not compare_digest(fields["csrf"],session.csrf)))
                or (path==RECOVER and cookie is not None)):return handler._json(403,DENIED)
        try:
            if path==ISSUE:
                code=self.client.issue(session.token,_secret(fields["current"])).reveal_text()
                # One response only; no storage, URL, hidden field or logging.
                page=layout(path,"Save your one-use recovery code",
                    '<p>Copy or securely write down this code now. It will not be displayed again. Keep it offline and private.</p>'
                    '<label for="issued-code">Recovery code (seven days)</label><input id="issued-code" readonly autocomplete="off" spellcheck="false" value="'+escape(code,quote=True)+'">'
                    '<p>Use this code with the same website account. Creating another code or changing your passphrase invalidates it.</p><a href="/attendee">Back to account</a>',
                    realm="attendee",training_only=True)
                return handler.respond(200,page,"text/html; charset=utf-8")
            if fields["password"]!=fields["confirm"]:return handler.respond(400,self.page(path,peer,notice="Passphrases did not match."),"text/html; charset=utf-8")
            self.client.recover(fields["handle"],_secret(fields["code"]),_secret(fields["password"]))
            return handler.respond(200,self.login.form("/attendee/signin","Recovery completed. Sign in with your new test passphrase.",
                training_only=True,peer=peer,recovery_enabled=True),"text/html; charset=utf-8")
        except Exception:
            try:page=self.page(path,peer,session,notice="Request not confirmed. Verify the test account and saved code or passphrase before retrying.")
            except ValueError:return handler._json(503,{"code":"UNAVAILABLE"})
            return handler.respond(403,page,"text/html; charset=utf-8")
