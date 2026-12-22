"""Independent local Website CLI; no production listener."""
import argparse
import json
from pathlib import Path
import signal
import sys
from .bootstrap import verified_foundation


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--foundation-candidate",required=True,type=Path)
    parser.add_argument("--config",type=Path)
    parser.add_argument("--port",type=int,default=0)
    parser.add_argument("--cert",type=Path)
    parser.add_argument("--key",type=Path)
    parser.add_argument("command",choices=("doctor","serve"))
    args=parser.parse_args()
    if not 0<=args.port<=65535 or (args.cert is None)!=(args.key is None):
        parser.error("Invalid local listener options")
    try:
        with verified_foundation(args.foundation_candidate) as (_, assets):
            from lfc_foundation.config import load_config
            from lfc_foundation.security import TlsServerPolicy
            from .runtime import WebsiteRuntime
            from .http_server import LocalServer
            config=load_config(args.config)
            if config.profile not in ("local","test"):raise ValueError("Local profile required")
            runtime=WebsiteRuntime(config)
            try:
                if not runtime.start()["ready"]:raise ValueError("Website not ready")
                if args.command=="doctor":
                    print(json.dumps(runtime.report()[1],sort_keys=True));return 0
                tls=None if args.cert is None else TlsServerPolicy(args.cert.absolute(),args.key.absolute())
                with LocalServer(args.port,runtime,tls,assets) as server:
                    print(json.dumps({"service":"LFC-Website","host":"127.0.0.1","port":server.server_port,
                                      "profile":runtime.profile,"scheme":"http" if tls is None else "https"}),flush=True)
                    def stop(_sig,_frame):raise KeyboardInterrupt
                    signal.signal(signal.SIGTERM,stop)
                    try:server.serve_forever(poll_interval=.1)
                    except KeyboardInterrupt:pass
                return 0
            finally:runtime.stop()
    except (OSError,ValueError,RuntimeError):
        print('{"code":"WEBSITE_START_FAILED"}',file=sys.stderr);return 2


if __name__=="__main__":raise SystemExit(main())
