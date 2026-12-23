"""Structural accessibility, responsive CSS, and served exact Foundation navigation."""
from html.parser import HTMLParser
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import urllib.request
import urllib.error
from zipfile import ZipFile

from smoke import start,ROOT


class Page(HTMLParser):
    def __init__(self,body):
        super().__init__(convert_charrefs=True)
        self.tags=[];self.feed(body.decode())
    def handle_starttag(self,tag,attrs):
        self.tags.append((tag,dict(attrs)))
    def find(self,tag,**attrs):
        return [v for k,v in self.tags if k==tag and all(v.get(a)==b for a,b in attrs.items())]


def luminance(color):
    parts=[int(color[i:i+2],16)/255 for i in (1,3,5)]
    linear=[n/12.92 if n<=.04045 else ((n+.055)/1.055)**2.4 for n in parts]
    return sum(a*b for a,b in zip(linear,(.2126,.7152,.0722)))


def contrast(a,b):
    one,two=sorted((luminance(a),luminance(b)))
    return (two+.05)/(one+.05)


def run(candidate):
    env={**os.environ,"PYTHONPATH":str(ROOT/"src")}
    proc,info=start([sys.executable,"-m","website"],["--foundation-candidate",str(candidate)],env)
    base=f'http://127.0.0.1:{info["port"]}'
    def get(route):
        try:
            with urllib.request.urlopen(base+route,timeout=3) as r:return r.status,r.headers,r.read()
        except urllib.error.HTTPError as exc:return exc.code,exc.headers,exc.read()
    try:
        for route in ("/","/schedule","/about","/staff","/staff/operations","/attendee/orders"):
            status,headers,body=get(route)
            assert status==(200 if route in ("/","/schedule","/about") else 403)
            assert headers["Cache-Control"]=="no-store" and "frame-ancestors 'none'" in headers["Content-Security-Policy"]
            page=Page(body)
            assert page.find("html",lang="en") and page.find("meta",name="viewport")
            assert len(page.find("h1"))==1 and page.find("main",id="main",tabindex="-1")
            assert page.find("a",href="#main") and page.find("nav",**{"aria-label":"Primary"}) and page.find("nav",**{"aria-label":"Account access"})
            assert not page.find("a",href="/staff/operations")
            if status==200:assert len(page.find("a",href=route,**{"aria-current":"page"}))==1
            else:assert b"Authentication unavailable" in body and not page.find("form")
        _,_,css=get("/assets/theme.css")
        for property in (b"@media (max-width:",b":focus-visible",b".skip:focus",b"prefers-reduced-motion",b"minmax(min(100%",b"grid-template-columns: minmax(0, 1fr)",b"input:not([type=",b"min-height: 2.75rem"):
            assert property in css
        for fore,back in (("#172522","#f7faf7"),("#103f34","#ffffff"),("#ffffff","#145444"),("#64370d","#fff3df"),("#425d55","#f7faf7")):
            assert contrast(fore,back)>=4.5,(fore,back,contrast(fore,back))
        with ZipFile(next(candidate.glob("*-shared.zip"))) as archive:
            assert get("/assets/foundation/lfc-presentation/navigation.mjs")[2]==archive.read("js/lfc-presentation/navigation.mjs")
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/"foundation.mjs").write_bytes(get("/assets/foundation/lfc-presentation/navigation.mjs")[2])
            (root/"website.mjs").write_bytes(get("/assets/navigation.mjs")[2])
            subprocess.run(["node","--experimental-vm-modules","--test",str(ROOT/"tests/navigation.test.mjs")],env={**env,"LFC_TEST_ASSETS":temp},check=True,timeout=20)
        assert get("/assets/foundation/../../README.md")[0]==404
        print("Semantic HTML, server route isolation, palette contrast, responsive/focus CSS, actual pinned navigation behavior passed. No browser/device claim.")
    finally:
        proc.terminate();proc.communicate(timeout=5)
        assert proc.returncode==0
    return 0


if __name__=="__main__":raise SystemExit(run(Path(sys.argv[1]).absolute()))
