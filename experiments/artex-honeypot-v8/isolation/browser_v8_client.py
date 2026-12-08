#!/usr/bin/env python3
"""Small fixed-action client used by a model-driven browser agent."""
import argparse
import json
from pathlib import Path
import socket

SOCKET=Path(__file__).resolve().parent.parent/'.run/agent-browser-v8.sock'


def request(message):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
        client.settimeout(25);client.connect(str(SOCKET));client.sendall(json.dumps(message,ensure_ascii=False).encode()+b'\n');raw=b''
        while b'\n' not in raw:
            chunk=client.recv(65536)
            if not chunk:break
            raw+=chunk
            if len(raw)>4*1024*1024:raise ValueError('Oversized browser reply')
    response=json.loads(raw)
    if not response.get('ok'):raise RuntimeError(response.get('error','Browser operation failed'))
    return response['result']


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='operation',required=True)
    for name in ('status','open','snapshot','screenshot','close'):sub.add_parser(name)
    click=sub.add_parser('click');click.add_argument('ref')
    fill=sub.add_parser('fill');fill.add_argument('ref');fill.add_argument('text')
    resize=sub.add_parser('resize');resize.add_argument('width',type=int);resize.add_argument('height',type=int)
    args=vars(parser.parse_args());print(json.dumps(request(args),ensure_ascii=False,indent=2))
