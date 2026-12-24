"""Exact Staff36/Reg30 real TLS private attendee boundary and free workflow.

Only loopback sockets are opened; RFC1918 binding/peer selection is validated
separately, not a claim of physical LAN acceptance.
"""
from pathlib import Path
from http.client import HTTPSConnection
from html.parser import HTMLParser
from urllib.parse import urlencode,urlsplit
import json,ssl,sys,socket

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(Path(sys.argv[4]).resolve() if len(sys.argv)>4 else ROOT/"src"),str(ROOT/"scripts")]
from website.bootstrap import verified_foundation
from devstack.current_packages import check_common


class Forms(HTMLParser):
    def __init__(self,html):
        super().__init__();self.forms={};self.current=None;self.feed(html)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="form":self.current=self.forms.setdefault(a["action"],{})
        if tag=="input" and self.current is not None and "name" in a:self.current[a["name"]]=a.get("value","")
    def handle_endtag(self,tag):
        if tag=="form":self.current=None


def denied(fn):
    try:fn()
    except (ValueError,TypeError):return
    raise AssertionError("Invalid binding accepted")


def run(candidate,staff,reg):
    check_common(staff,reg)
    with verified_foundation(candidate) as (_,assets):
        sys.path[:0]=[str(staff),str(reg)]
        from website.private_attendee_bench import PrivateAttendeeBinding,PrivateAttendeeServer
        from website.public_bench import PublicBenchBinding
        from lfc_foundation.security import TlsServerPolicy
        from devstack.stack import stack
        assert PrivateAttendeeBinding("192.168.1.143",("192.168.1.10","192.168.1.11"),60).peers
        for args in (("0.0.0.0",("192.168.1.10",)),("8.8.8.8",("192.168.1.10",)),
                     ("192.168.1.143",("8.8.8.8",)),("192.168.1.143",("192.168.1.10","192.168.1.10")),
                     ("127.0.0.1",("127.0.0.1",)),("192.168.255.255",("192.168.1.10",)),
                     ("192.168.1.143",("192.168.1.10",),0)):
            denied(lambda args=args:PrivateAttendeeBinding(*args))
        with stack(assets,local_accounts=True,public_bench=True,private_bench=True) as demo:
            server=demo["private_bench"];origin=demo["private_bench_url"];other=demo["url"];public=demo["public_bench_url"]
            context=ssl.create_default_context(cafile=str(demo["ca"]))
            denied(lambda:PrivateAttendeeServer(PublicBenchBinding("127.0.0.1",("127.0.0.1",),loopback_probe=True),
                0,server.runtime,TlsServerPolicy(demo["ca"],demo["ca"].parent/"key.pem"),registration=server.registration,attendee_sessions=server.attendee_sessions,
                attendee_login=server.attendee_login))
            def req(path, *, form=None, cookie=None, expected=200, headers=None, source=None, site=origin, method=None):
                parsed=urlsplit(site);h=dict(headers or {})
                if cookie:h["Cookie"]=cookie
                data=None
                if form is not None:
                    h.setdefault("Origin",site);h["Content-Type"]="application/x-www-form-urlencoded";data=urlencode(form).encode()
                conn=HTTPSConnection(parsed.hostname,parsed.port,context=context,timeout=5,source_address=source)
                try:
                    conn.request(method or ("GET" if form is None else "POST"),path,data,h)
                    res=conn.getresponse();body=res.read().decode("utf-8")
                    assert res.status==expected,(path,res.status,expected,body[:100])
                    return body,dict(res.headers)
                finally:conn.close()
            root,_=req("/")
            assert "Attendee training" in root and "Staff access" not in root
            for path in ("/staff","/staff/editorial","/attendee/unknown","/healthz"):
                req(path,expected=404)
            for raw in ("//attendee/signin","/attendee/signin?x=y","/attendee/signin#fragment"):
                req(raw,expected=403)
            req("/attendee/signin",expected=403,headers={"Host":"192.168.1.10:8888"})
            req("/attendee/signin",expected=403,headers={"X-Forwarded-For":"127.0.0.1"})
            req("/attendee/signin",expected=403,headers={"Authorization":"Bearer "+("A"*43)})
            req("/attendee/signin",expected=403,method="HEAD")
            req("/attendee/signin",expected=403,headers={"Expect":"100-continue"})
            assert not server.attendee_peer_allowed("127.0.0.2")
            try:req("/attendee/signin",source=("127.0.0.2",0))
            except (OSError,ssl.SSLError):pass
            else:raise AssertionError("Unlisted raw peer reached TLS")
            create,_=req("/attendee/create")
            fields=Forms(create).forms["/attendee/create"]
            assert "Staff access" not in create
            handle="test-private-browser";old="synthetic private passphrase 1";new="synthetic private passphrase 2"
            fields.update(handle=handle,password=old,confirm=old)
            req("/attendee/create",form=fields,headers={"Origin":"https://not-site.invalid"},expected=403)
            req("/attendee/create",form=fields)
            req("/attendee/create",form=fields,expected=403)
            def login(site,pw):
                page,_=req("/attendee/signin",site=site);body=Forms(page).forms["/attendee/signin"]
                body.update(handle=handle,password=pw)
                _,hdr=req("/attendee/signin",form=body,site=site,expected=303)
                assert all(x in hdr["Set-Cookie"] for x in ("Secure","HttpOnly","SameSite=Strict","Path=/attendee"))
                return hdr["Set-Cookie"].split(";",1)[0]
            cookie=login(origin,old)
            session=server.attendee_sessions.get(cookie,peer="127.0.0.1")
            assert session is not None and server.attendee_sessions.get(cookie,peer="192.168.1.10") is None
            assert not server.attendee_sessions.drop(cookie,peer="192.168.1.10")
            assert server.attendee_sessions.get(cookie,peer="127.0.0.1") is session
            one=server.attendee_login.form_nonce("/attendee/signin",peer="192.168.1.10")
            assert not server.attendee_login.consume("/attendee/signin",one,peer="192.168.1.11")
            assert server.attendee_login.consume("/attendee/signin",one,peer="192.168.1.10")
            assert not server.attendee_login.consume("/attendee/signin",one,peer="192.168.1.10")
            account,_=req("/attendee",cookie=cookie)
            assert "Staff access" not in account and "/attendee/privacy" not in account and "/attendee/test-payment" not in account
            form=Forms(account).forms["/attendee/profile"];form["display_name"]="Synthetic private training"
            account,_=req("/attendee/profile",form=form,cookie=cookie)
            forms=Forms(account).forms
            assert "Synthetic private training" in account and "/attendee/privacy" not in forms and "/attendee/consent" not in forms
            req("/attendee/privacy",form={"csrf":session.csrf},cookie=cookie,expected=404)
            req("/attendee/test-payment",form={"csrf":session.csrf},cookie=cookie,expected=404)
            req("/attendee/reserve",form={**forms["/attendee/reserve"],"tier_id":"00000000-0000-4000-8000-000000000000"},cookie=cookie,expected=400)
            account,_=req("/attendee/reserve",form=forms["/attendee/reserve"],cookie=cookie)
            account,_=req("/attendee/checkout",form=Forms(account).forms["/attendee/checkout"],cookie=cookie)
            assert "confirmed" in account and "/attendee/test-payment" not in account
            req("/attendee/signin",site=public,expected=403)
            req("/attendee",site=public,cookie=cookie,expected=403)
            other_cookie=login(other,old)
            page,_=req("/attendee/password",cookie=other_cookie,site=other)
            fields=Forms(page).forms["/attendee/password"];fields.update(current=old,password=new,confirm=new)
            req("/attendee/password",form=fields,cookie=other_cookie,site=other,expected=303)
            _,headers=req("/attendee",cookie=cookie,expected=303)
            assert headers["Location"]=="/attendee/signin" and "Max-Age=0" in headers["Set-Cookie"]
            fresh=login(origin,new)
            page,_=req("/attendee",cookie=fresh)
            assert "Synthetic private training" in page and "confirmed" in page
            req("/attendee/logout",form=Forms(page).forms["/attendee/logout"],cookie=fresh,expected=303)
            req("/attendee",cookie=fresh,expected=303)
            server.deadline=0
            try:req("/")
            except (OSError,ssl.SSLError):pass
            else:raise AssertionError("Expired raw peer reached TLS")
        print("PASS exact private training binding, raw peer and lifetime denial, real TLS forms free profile/order and two-way browser revocation; strict public and unsupported routes denied.")


if __name__=="__main__":run(*(Path(x).resolve() for x in sys.argv[1:4]))
