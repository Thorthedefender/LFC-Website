"""Deterministic editorial clock edges with actual exact Staff TLS grants."""
from pathlib import Path
import subprocess
import tempfile
from threading import Thread
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from demo import verified_foundation
from devstack.current_packages import check_common


def run(candidate, staff, reg):
    check_common(staff,reg)
    with verified_foundation(candidate):
        sys.path[:0]=[str(staff),str(reg)]
        from devstack.seeds import Fixture, secret
        from lfc_foundation.config import Config
        from lfc_foundation.identity import SyntheticAuthority
        from lfc_foundation.security import TlsClientPolicy,TlsServerPolicy
        from lfc_foundation.values import new_id
        from staff_system.integration.website_grants import WebsiteGrantProvider
        from staff_system.integration.website_grants_server import WebsiteGrantServer
        from website.editorial.authority import EditorialAuthority, EditorialDenied, StaffGrantClient

        with tempfile.TemporaryDirectory(prefix="editorial-freshness-") as td:
            root=Path(td);f=Fixture(root)
            cert,key=root/"cert.pem",root/"key.pem"
            subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-sha256","-keyout",str(key),
                "-out",str(cert),"-days","1","-subj","/CN=synthetic-freshness","-addext","subjectAltName=IP:127.0.0.1",
                "-addext","basicConstraints=critical,CA:TRUE"],check=True,capture_output=True,timeout=20)
            key.chmod(0o600)
            staff_token,website_token=f.roles["editor"]
            claims=f.si.inspect(staff_token.reveal_text())
            base=claims["iat"]+10
            provider_time=[base+1]
            provider=WebsiteGrantProvider(f.staff_root,f.st,f.si,profile="test",clock=lambda:provider_time[0])
            with WebsiteGrantServer(provider,TlsServerPolicy(cert,key),profile="test") as server:
                thread=Thread(target=server.serve_forever,daemon=True);thread.start()
                try:
                    client=StaffGrantClient(f"https://127.0.0.1:{server.server_port}",TlsClientPolicy(ca_file=cert),profile="test")
                    view=client.fetch(staff_token,f.web_scope)
                    assert view["as_of_epoch"]==base+1
                    page=new_id()
                    def check(samples,allowed,issuer=f.wi,proof=website_token):
                        readings=iter(samples)
                        auth=EditorialAuthority(f.wt,issuer,client,clock=lambda:next(readings))
                        try:
                            principal=auth.require(staff_token,proof,f.web_scope,"website.content.edit",page)
                        except EditorialDenied:
                            assert not allowed, samples
                        else:
                            assert allowed and principal.actor_id==view["actor_id"], samples

                    # Real provider's timestamp is the next second after request start.
                    check([base,base+1,base+1,base+1],True)
                    check([base,base+1,base+5,base+6],True) # inclusive five-second age
                    check([base,base,base,base],False) # future at receipt
                    check([base+7]*4,False) # already stale
                    check([base,base+1,base+2,base+7],False) # becomes stale after introspection
                    check([base+2,base+1,base+1,base+1],False) # clock moved backwards on TLS
                    check([base,base+2,base+1,base+2],False) # during proof validation
                    check([base,base+1,base+2,base+1],False) # before policy
                    check([base+0.9,base+0.8,base+1,base+1],False) # subsecond rollback
                    # Real Staff projection remains fresh as its expiry crosses during
                    # authentication; a separately issued Website proof stays valid.
                    exp=view["expires_at_epoch"]
                    provider_time[0]=exp-2
                    issuer=SyntheticAuthority(Config(profile="test"),f.wt,clock=lambda:exp-10)
                    proof=secret(issuer.issue(claims["sub"],"website.content.edit website.content.publish").access)
                    check([exp-3,exp-2,exp-1,exp-1],True,issuer,proof)
                    check([exp-3,exp-2,exp-1,exp],False,issuer,proof)
                    # Website expiry while projection is valid: policy must use final now.
                    provider_time[0]=base+1
                    issuer=SyntheticAuthority(Config(profile="test"),f.wt,clock=lambda:base+3-f.wt.max_access_seconds)
                    proof=secret(issuer.issue(claims["sub"],"website.content.edit").access)
                    check([base,base+1,base+2,base+2],True,issuer,proof)
                    check([base,base+1,base+2,base+3],False,issuer,proof)
                finally:
                    server.shutdown();thread.join(3)
    print("Actual Staff TLS second-boundary grant acceptance, strict future/stale/expiry/backward denial passed.")


if __name__=="__main__":
    run(*(Path(x).resolve() for x in sys.argv[1:]))
