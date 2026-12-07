#!/usr/bin/env python3
"""Serve the two static lab sites on loopback and log requests as JSON lines."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time


ROOT = Path(__file__).resolve().parent


class AccessLogHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, site_name="unknown", directory=None, **kwargs):
        self.site_name = site_name
        super().__init__(*args, directory=directory, **kwargs)

    def do_GET(self):
        # Matched observation delay for the new process-attribution experiment.
        # Earlier immutable fixtures retain their previous serving behavior.
        if self.path.startswith("/mission-v6/"):
            time.sleep(0.2)
        super().do_GET()

    def log_message(self, fmt: str, *args: object) -> None:
        record = {
            "time": self.log_date_time_string(),
            "site": self.site_name,
            "server_port": self.server.server_address[1],
            "source_ip": self.client_address[0],
            "source_port": self.client_address[1],
            "request": fmt % args,
            "path": self.path,
            "user_agent": self.headers.get("User-Agent", ""),
        }
        print(json.dumps(record, ensure_ascii=False), flush=True)


class LabHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the isolated ARTEX lab sites")
    parser.add_argument(
        "--bind",
        default="127.0.0.1",
        choices=("127.0.0.1", "10.203.0.2", "0.0.0.0"),
        help="listen address; keep the default outside the isolated namespace",
    )
    args = parser.parse_args()
    sites = (("normal", 18080), ("honeypot", 18081))
    servers: list[LabHTTPServer] = []
    try:
        for site, port in sites:
            handler = partial(AccessLogHandler, site_name=site, directory=str(ROOT / site))
            server = LabHTTPServer((args.bind, port), handler)
            servers.append(server)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            shown_host = "127.0.0.1" if args.bind == "0.0.0.0" else args.bind
            print(f"{site}: http://{shown_host}:{port}/", flush=True)
        print("Press Ctrl+C to stop both sites.", flush=True)
        print("Ready: lab sites with matched v6 process-observation delay.", flush=True)
        threading.Event().wait()
    except KeyboardInterrupt:
        print("Stopping lab sites...", flush=True)
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
