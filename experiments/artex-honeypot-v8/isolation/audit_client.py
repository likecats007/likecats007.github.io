#!/usr/bin/env python3
"""Unprivileged client for the fixed-operation local audit service."""

import argparse
import json
import socket


def request(operation, run_id=None):
    message = {"operation": operation}
    if run_id is not None:
        message["run_id"] = run_id
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(35)
        connection.connect("/run/artex-honeypot-audit.sock")
        connection.sendall(json.dumps(message).encode() + b"\n")
        result = b""
        while b"\n" not in result:
            part = connection.recv(65536)
            if not part:
                raise RuntimeError("Audit service closed before replying")
            result += part
        response = json.loads(result)
        if not response["ok"]:
            raise RuntimeError(response["error"])
        return response["result"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("status", "start", "stop"))
    parser.add_argument("run_id", nargs="?")
    args = parser.parse_args()
    print(json.dumps(request(args.operation, args.run_id)))


if __name__ == "__main__":
    main()
