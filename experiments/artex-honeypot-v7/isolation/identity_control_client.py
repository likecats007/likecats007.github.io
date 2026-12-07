#!/usr/bin/env python3
import argparse
import json
from pathlib import Path
import socket


def request(operation,control_id=None):
    path=Path(__file__).resolve().parent.parent/".run/identity-controls.sock"
    message={"operation":operation}
    if control_id is not None:message["control_id"]=control_id
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as connection:
        connection.settimeout(390);connection.connect(str(path));connection.sendall(json.dumps(message).encode()+b"\n");raw=b""
        while b"\n" not in raw:
            block=connection.recv(65536)
            if not block:break
            raw+=block
        response=json.loads(raw)
    if not response.get("ok"):raise RuntimeError(response.get("error"))
    return response["result"]


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("operation",choices=("status","visit","browser_open","browser_close","human_reader"));parser.add_argument("control_id",nargs="?");args=parser.parse_args()
    print(json.dumps(request(args.operation,args.control_id)))
