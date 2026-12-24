"""Offline policy rehearsal for the public Website edge; not a deployed server.

The selected transport supplies scheme; no request forwarding headers confer
authority. Only public GET/HEAD routes are in the rehearsal. Protected account
routing and real production credentials remain a separate approved design.
"""
from dataclasses import dataclass
import re
from urllib.parse import unquote_to_bytes

CANONICAL="louisianafurryconvention.net"
ALIAS="louisianafurryconvention.com"
PUBLIC=frozenset(("/", "/schedule", "/registration", "/vendors", "/news", "/panels",
                 "/search", "/robots.txt", "/sitemap.xml"))
ASSET=re.compile(r"/assets/[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}")
IDENTIFIER=r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}"
EVENT=re.compile(r"/events/"+IDENTIFIER+"/"+IDENTIFIER+
                 r"(?:/info/[a-z-]{1,40}|/pages/[a-z0-9-]{1,80}|/media(?:/"+IDENTIFIER+r"\.png)?)?")
QUERY_KEYS={"/search":{"q"},"/schedule":{"zone"}}
HEX=re.compile(r"%[0-9A-Fa-f]{2}")
SAFE_QUERY=re.compile(r"[A-Za-z0-9._~!$&'()*+,;=:@/?%+-]*")


@dataclass(frozen=True)
class Decision:
    code:int
    location:str|None=None
    forward_public:bool=False


def valid_target(target):
    if (type(target) is not str or not 1<=len(target)<=2048 or not target.isascii()
            or not target.startswith("/") or target.startswith("//")
            or any(ord(c)<33 or ord(c)>126 for c in target)
            or "\\" in target or "#" in target):
        return False
    path,separator,query=target.partition("?")
    # Reject ambiguous encoded path separators, double-decoding, percent
    # encodings and traversal rather than relying on a backend normalizer.
    if "%" in path or "//" in path or any(part in (".","..") for part in path.split("/")):
        return False
    if not (path in PUBLIC or ASSET.fullmatch(path) or EVENT.fullmatch(path)):
        return False
    if separator:
        if not query or not SAFE_QUERY.fullmatch(query) or "%" in HEX.sub("",query):
            return False
        decoded=unquote_to_bytes(query)
        try:decoded_text=decoded.decode("utf-8",errors="strict")
        except UnicodeError:return False
        if (any(ord(c)<32 or 127<=ord(c)<=159 for c in decoded_text)
                or "\\" in decoded_text or "#" in decoded_text
                or HEX.search(decoded_text)):
            return False
        pairs=query.split("&")
        if len(pairs)!=1 or "=" not in pairs[0]:
            return False
        name,value=pairs[0].split("=",1)
        if name not in QUERY_KEYS.get(path,set()) or not value or len(value)>512:
            return False
    return True


def decide(scheme,host,method,target,*,forwarded=False):
    """Fixed destination, no arbitrary host/path, no nonpublic operation.

    This returns a decision only. Even a public-forward decision does not
    authorize exposing the existing TEST provider or binding a public port.
    """
    if (type(scheme) is not str or scheme not in ("http","https") or
            type(host) is not str or host not in (CANONICAL,ALIAS) or
            type(forwarded) is not bool or forwarded):
        return Decision(400)
    if method not in ("GET","HEAD"):
        return Decision(405)
    if not valid_target(target):
        return Decision(404)
    if scheme=="https" and host==CANONICAL:
        return Decision(200,forward_public=True)
    # 308 is safe here because only GET/HEAD are approved by this policy.
    return Decision(308,"https://"+CANONICAL+target)
