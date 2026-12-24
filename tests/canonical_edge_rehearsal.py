"""Local pure and actual HTTP response rehearsal, no external DNS or ports."""
from http.client import HTTPConnection
from http.server import HTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from threading import Thread
from unittest import TestCase,main
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts/production_rehearsal"))
from canonical_edge import decide,CANONICAL,ALIAS


class EdgeRehearsal(TestCase):
    def test_fixed_https_redirect(self):
        for scheme,host in (("http",ALIAS),("https",ALIAS),("http",CANONICAL)):
            for method in ("GET","HEAD"):
                for path in ("/","/registration","/search?q=venue%20travel","/schedule?zone=America%2FChicago","/assets/theme.css"):
                    decision=decide(scheme,host,method,path)
                    self.assertEqual(decision.code,308)
                    self.assertEqual(decision.location,"https://"+CANONICAL+path)
                    self.assertFalse(decision.forward_public)
        self.assertTrue(decide("https",CANONICAL,"GET","/registration").forward_public)

    def test_host_injection_private_and_ambiguous_targets_denied(self):
        for host in (CANONICAL+":443",CANONICAL+".",CANONICAL+"@evil.invalid",ALIAS+"\r\nX: hi","evil.invalid",""):
            self.assertEqual(decide("https",host,"GET","/").code,400)
        self.assertEqual(decide("https",CANONICAL,"GET","/",forwarded=True).code,400)
        for method in ("POST","PUT","DELETE","OPTIONS","CONNECT","TRACE"):
            self.assertEqual(decide("https",ALIAS,method,"/").code,405)
        for target in ("//evil.invalid","https://evil.invalid","/\\evil.invalid","/%2f%2fevil.invalid",
                       "/assets/../staff","/assets/%252e%252e","/staff","/attendee","/owner","/master",
                       "/__fixture/signin","/readyz","/public/v1/events/secret","/search?q=%0D%0ALocation:evil",
                       "/search?q=%","/search?q=%ff","/search?q=%C2%85","/search?q=%250d%250a","/search?q=a&redirect=evil","/registration?secret=x","/schedule?zone=",
                       "/search?q=%5cfoo","/search?q=x%23fragment"):
            decision=decide("https",ALIAS,"GET",target)
            self.assertEqual(decision.code,404,target)
            self.assertIsNone(decision.location)

    def test_actual_local_response_no_backend_or_redirect_injection(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):self.handle_rehearsal()
            def do_HEAD(self):self.handle_rehearsal()
            def do_POST(self):self.handle_rehearsal()
            def log_message(self,*args):pass
            def handle_rehearsal(self):
                hosts=self.headers.get_all("Host") or []
                forwarded=any(h.lower()=="forwarded" or h.lower().startswith("x-forwarded-") for h in self.headers)
                result=decide("http",hosts[0] if len(hosts)==1 else None,self.command,self.path,forwarded=forwarded)
                self.send_response(result.code)
                if result.location is not None:self.send_header("Location",result.location)
                self.send_header("Cache-Control","no-store")
                self.send_header("Content-Length","0")
                self.end_headers()
        with HTTPServer(("127.0.0.1",0),Handler) as server:
            worker=Thread(target=server.serve_forever,daemon=True);worker.start()
            def req(method,path,host,headers=None):
                connection=HTTPConnection("127.0.0.1",server.server_port,timeout=4)
                try:
                    connection.request(method,path,headers={"Host":host,**(headers or {})})
                    response=connection.getresponse();headers=dict(response.getheaders())
                    self.assertEqual(response.read(),b"")
                    return response.status,headers.get("Location")
                finally:connection.close()
            try:
                self.assertEqual(req("GET","/search?q=venue%20travel",ALIAS),(308,"https://"+CANONICAL+"/search?q=venue%20travel"))
                self.assertEqual(req("HEAD","/",CANONICAL),(308,"https://"+CANONICAL+"/"))
                self.assertEqual(req("GET","/","evil.invalid"),(400,None))
                self.assertEqual(req("GET","/",ALIAS,{"X-Forwarded-Host":CANONICAL}),(400,None))
                self.assertEqual(req("GET","/master",ALIAS),(404,None))
                self.assertEqual(req("POST","/",ALIAS),(405,None))
            finally:server.shutdown();worker.join(3)


if __name__=="__main__":main()
