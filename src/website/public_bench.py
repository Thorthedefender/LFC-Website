"""Explicit, bounded, read-only HTTPS presentation of synthetic published data."""
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
import re
from time import monotonic
from urllib.parse import urlsplit
from http.server import HTTPServer

from lfc_foundation.security import TlsServerPolicy
from .http_server import Handler, LocalServer, SCOPED_LISTING
from .runtime import WebsiteRuntime


NETWORKS = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
STATIC = frozenset(("/", "/about", "/schedule", "/registration", "/news", "/vendors",
                    "/panels", "/search", "/sitemap.xml", "/robots.txt"))
EVENT = re.compile(r"/events/[a-f0-9-]{36}/[a-f0-9-]{36}(?:/info/[a-z-]{1,40}|/pages/[a-z0-9-]{1,80}|/media(?:/[a-f0-9-]{36}\.png)?)?")
CREDENTIAL_HEADERS = ("Authorization", "Proxy-Authorization", "Cookie", "X-LFC-Reg-Proof",
                      "Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto",
                      "Transfer-Encoding", "Content-Length", "Expect")


def _address(value):
    if type(value) is not str:
        raise ValueError("EXPLICIT_IPV4_REQUIRED")
    address = IPv4Address(value)
    if str(address) != value:
        raise ValueError("EXPLICIT_IPV4_REQUIRED")
    return address


@dataclass(frozen=True)
class PublicBenchBinding:
    bind: str
    peers: tuple
    lifetime: int = 900
    loopback_probe: bool = False

    def __post_init__(self):
        if (type(self.peers) is not tuple or not 1 <= len(self.peers) <= 16 or
                type(self.lifetime) is not int or not 1 <= self.lifetime <= 900 or
                type(self.loopback_probe) is not bool):
            raise ValueError("INVALID_BENCH_BINDING")
        addresses = tuple(map(_address, (self.bind, *self.peers)))
        if len(set(self.peers)) != len(self.peers):
            raise ValueError("DUPLICATE_BENCH_PEERS")
        if self.loopback_probe:
            if any(str(a) != "127.0.0.1" for a in addresses):
                raise ValueError("LOOPBACK_PROBE_ONLY")
        elif any(not any(a in n and a not in (n.network_address, n.broadcast_address)
                         for n in NETWORKS) for a in addresses):
            raise ValueError("RFC1918_ADDRESS_REQUIRED")


class PublicBenchHandler(Handler):
    """Never reach private handlers, even if those routes expand in future releases."""
    server_version = "LFC-Website-Bench"

    def _deny(self):
        return self._json(403, {"code": "PUBLIC_BENCH_DENIED"})

    def parse_request(self):
        if not super().parse_request():
            return False
        if (not self.server.active() or not self.server.allowed_peer(self.client_address[0])
                or self.headers.get_all("Host", []) != [self.server.authority]
                or any(name in self.headers for name in CREDENTIAL_HEADERS)):
            self._deny()
            return False
        origins = self.headers.get_all("Origin", [])
        if origins and origins != [self.server.public_origin]:
            self._deny()
            return False
        if self.command not in ("GET", "HEAD"):
            self._deny()
            return False
        return True

    def do_GET(self):
        # Reject network-path references before BaseHTTPRequestHandler normalizes them.
        target = self.requestline.split()[1]
        if (not target.startswith("/") or target.startswith("//") or "#" in target
                or len(target) > 1024 or "\\" in target or
                any(ord(c) < 32 or ord(c) >= 127 for c in target)):
            return self._deny()
        parsed = urlsplit(target)
        path = parsed.path
        if parsed.scheme or parsed.netloc or parsed.fragment:
            return self._deny()
        listing=SCOPED_LISTING.fullmatch(path)
        if parsed.query and path not in ("/search", "/schedule") and not (listing and listing.group(3) in ("schedule","vendors")):
            return self._deny()
        if path not in STATIC and path not in self.server.assets and not EVENT.fullmatch(path) and not listing:
            return self._deny()
        # The inherited renderer uses exact path matches for assets and published pages.
        return super().do_GET()

    do_HEAD = do_GET

    def respond(self, code, payload, content_type, **kwargs):
        if not self.server.active():
            code, payload, content_type = 403, b'{"code":"PUBLIC_BENCH_EXPIRED"}', "application/json"
        return super().respond(code, payload, content_type, **kwargs)


class PublicBenchServer(LocalServer):
    """Separate public presentation port; raw peer checked before TLS handshake."""

    def __init__(self, binding, port, runtime, tls, assets=None, store_root=None, *,
                 staff_public=None, registration=None):
        if (type(binding) is not PublicBenchBinding or type(runtime) is not WebsiteRuntime
                or runtime.profile != "test" or type(tls) is not TlsServerPolicy or tls.minimum_version != "1.3"
                or type(port) is not int or not (port == 0 or 1024 <= port <= 65535)):
            raise ValueError("SYNTHETIC_TLS_BENCH_REQUIRED")
        self.binding = binding
        self.deadline = monotonic() + binding.lifetime
        super().__init__(port, runtime, tls, assets, store_root, staff_public=staff_public,
                         registration=registration)

    @property
    def authority(self):
        return f"{self.binding.bind}:{self.server_port}"

    @property
    def listener_address(self):
        return self.binding.bind

    @property
    def handler_class(self):
        return PublicBenchHandler

    def configure_tls(self, tls):
        # Keep the listening socket raw so a rejected peer cannot initiate TLS.
        self._tls_context = tls.context()

    def active(self):
        return monotonic() < self.deadline

    def allowed_peer(self, address):
        return address in self.binding.peers

    def get_request(self):
        sock, peer = HTTPServer.get_request(self)
        try:
            if not self.active() or not self.allowed_peer(peer[0]):
                raise OSError("BENCH_PEER_DENIED")
            sock.settimeout(min(3, max(.001, self.deadline - monotonic())))
            secure = self._tls_context.wrap_socket(sock, server_side=True)
            if not self.active():
                secure.close()
                raise OSError("BENCH_EXPIRED")
            return secure, peer
        except BaseException:
            sock.close()
            raise
