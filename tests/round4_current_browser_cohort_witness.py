"""Local actual Website->Registration->Staff TLS source integration.

No candidate admission, pin changes, deployment, or real payment. Existing
historical package-backed entry point retains its exact artifact checks.
"""
from hashlib import sha1,sha256
from pathlib import Path
import json,subprocess,sys

ROOT=Path(__file__).resolve().parents[1]
STAFF_TREE="dcab55190d6c7e561bb97ebafcccb03666cdd82c"
REG_TREE="d7cf5254d389af98a48df61b16edcce95e1e446e"

def verify_source(root,tree):
    if subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD^{tree}"],text=True).strip()!=tree:
        raise ValueError("Exact reviewed source tree required")
    if subprocess.check_output(["git","-C",str(root),"status","--porcelain"],text=True):
        raise ValueError("Clean reviewed source required")
    raw=subprocess.check_output(["git","-C",str(root),"ls-tree","-rz","HEAD","src"])
    expected=set()
    for entry in filter(None,raw.split(b"\0")):
        meta,name=entry.split(b"\t",1);mode,kind,digest=meta.decode().split()
        name=name.decode();path=root/name
        if mode!="100644" or kind!="blob" or path.is_symlink() or not path.is_file():
            raise ValueError("Unexpected source entry")
        data=path.read_bytes()
        if sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()!=digest:
            raise ValueError("Source blob differs")
        expected.add(name)
    actual={str(p.relative_to(root)) for p in (root/"src").rglob("*") if not p.is_dir() or p.is_symlink()}
    if not expected or expected!=actual:raise ValueError("Source inventory differs")
    return len(expected)

def main(staff,reg,foundation):
    staff_count=verify_source(staff,STAFF_TREE);reg_count=verify_source(reg,REG_TREE)
    pin=json.loads((ROOT/"src/website/integration/reg-registration-pin.json").read_bytes())
    for target,member in (("reg-registration-v1.json","reg_system/webapi/registration-v1.json"),
                          ("reg-portal-v1.json","reg_system/portal/portal-v1.json")):
        raw=(reg/"src"/member).read_bytes()
        if sha256(raw).hexdigest()!=pin["contracts"][target] or raw!=(ROOT/"src/website/integration"/target).read_bytes():
            raise ValueError("Reg contract pin mismatch")
    reg_pin=json.loads((reg/"src/reg_system/integration/staff-provider-pin.json").read_bytes())
    raw=(staff/"src/staff_system/integration/event-reference-v1.json").read_bytes()
    if sha256(raw).hexdigest()!=reg_pin["contract_sha256"] or raw!=(reg/"src/reg_system/integration/event-reference-v1.json").read_bytes():
        raise ValueError("Staff contract pin mismatch")
    print("Verified current source blobs:",staff_count,reg_count,flush=True)
    from registration_views import run_suite
    return run_suite(foundation,staff/"src",reg/"src",expected_migrations=list(range(1,15)))

if __name__=="__main__":
    if len(sys.argv)!=4:raise SystemExit("Usage: witness EXACT_STAFF_SOURCE EXACT_REG_SOURCE SIGNED_FOUNDATION")
    raise SystemExit(main(*(Path(p).resolve(strict=True) for p in sys.argv[1:])))
