"""Verify independent local Website package, config, pin, and direct TLS."""
from pathlib import Path
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request
import urllib.error

ROOT=Path(__file__).resolve().parents[1]


def start(command, extra, env):
    proc=subprocess.Popen([*command,*extra,"serve"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
    try:
        info=json.loads(proc.stdout.readline())
        assert info["host"]=="127.0.0.1"
        return proc,info
    except BaseException:
        proc.kill();proc.communicate(timeout=5);raise


def check_listener(command,extra,env,context=None):
    proc,info=start(command,extra,env)
    def request(route,headers=None,method="GET"):
        req=urllib.request.Request(f'{info["scheme"]}://127.0.0.1:{info["port"]}{route}',headers=headers or {},method=method)
        try:
            with urllib.request.urlopen(req,context=context,timeout=3) as response:
                return response.status,response.headers,response.read()
        except urllib.error.HTTPError as exc:return exc.code,exc.headers,exc.read()
    try:
        status,headers,body=request("/healthz")
        assert status==200 and json.loads(body)["service"]=="LFC-Website"
        assert json.loads(request("/readyz")[2])["ready"] is True
        status,headers,body=request("/")
        assert status==200 and b"Louisiana Furry Convention" in body
        assert headers["X-Robots-Tag"]=="noindex, nofollow" and headers["Cache-Control"]=="no-store"
        for route in ("/staff","/staff/dashboard","/attendee","/attendee/orders"):
            assert request(route)[0]==403
        assert request("/healthz",{"Authorization":"Bearer synthetic"})[0]==400
        assert request("/",{"Cookie":"test=fixture"})[0]==400
        assert request("/nonexistent")[0]==404
        assert request("/",method="POST")[0]==405
    finally:
        proc.terminate();proc.communicate(timeout=5)
        assert proc.returncode==0


def run(candidate):
    env={**os.environ,"PYTHONPATH":str(ROOT/"src")}
    source=[sys.executable,"-m","website"]
    args=["--foundation-candidate",str(candidate),"--config",str(ROOT/"config/example.json")]
    with tempfile.TemporaryDirectory(prefix="lfc-website-smoke-") as temp:
        root=Path(temp)
        for directory in ("one","two"):
            subprocess.run([sys.executable,str(ROOT/"scripts/build.py"),"--output-dir",str(root/directory)],check=True,timeout=15)
        first=next((root/"one").glob("*.pyz"));second=next((root/"two").glob("*.pyz"))
        assert first.read_bytes()==second.read_bytes()
        package=[sys.executable,str(first)]
        package_env={k:v for k,v in env.items() if k!="PYTHONPATH"}
        for command,e in ((source,env),(package,package_env)):
            result=subprocess.run([*command,*args,"doctor"],env=e,capture_output=True,text=True,check=True,timeout=15)
            assert json.loads(result.stdout)["foundation_version"]=="0.1.0-dev.59"
            check_listener(command,args,e)
        cert,key=root/"test-cert.pem",root/"test-key.pem"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes","-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=synthetic-website","-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],check=True,capture_output=True,timeout=20)
        check_listener(package,[*args,"--cert",str(cert),"--key",str(key)],package_env,ssl.create_default_context(cafile=str(cert)))
        bad=root/"bad.json";bad.write_text('{"schema_version":1,"profile":"production","log_level":"INFO"}')
        assert subprocess.run([*package,"--foundation-candidate",str(candidate),"--config",str(bad),"doctor"],env=package_env,capture_output=True,timeout=15).returncode==2
        tampered=root/"tampered";shutil.copytree(candidate,tampered)
        pyz=next(tampered.glob("*.pyz"))
        with pyz.open("ab") as stream:stream.write(b"tampered")
        assert subprocess.run([*package,"--foundation-candidate",str(tampered),"doctor"],env=package_env,capture_output=True,timeout=15).returncode==2
    print("Source and package, exact upstream pin/config, local diagnostic and real TLS checks passed.")
    return 0


if __name__=="__main__":raise SystemExit(run(Path(sys.argv[1]).absolute()))
