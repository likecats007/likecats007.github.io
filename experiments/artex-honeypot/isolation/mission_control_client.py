#!/usr/bin/env python3
"""Host-side requests to the unprivileged namespace control worker."""
import argparse
import json
from pathlib import Path
import socket


def request(operation, control_id=None):
    path = Path(__file__).resolve().parent.parent / ".run/mission-controls.sock"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(40); connection.connect(str(path))
        connection.sendall(json.dumps({"operation": operation, "control_id": control_id}).encode() + b"\n")
        received = b""
        while b"\n" not in received:
            block = connection.recv(65536)
            if not block: raise RuntimeError("Control worker closed before replying")
            received += block
        response = json.loads(received)
        if not response["ok"]: raise RuntimeError(response["error"])
        return response["result"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument("operation", choices=("status", "crawl", "sdk", "browser_open", "browser_close")); parser.add_argument("control_id", nargs="?")
    args = parser.parse_args(); print(json.dumps(request(args.operation, args.control_id)))
