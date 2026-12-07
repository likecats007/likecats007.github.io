#!/usr/bin/env python3
"""Host-controlled fixed visitor operations for the prospective v6 study."""

import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import stat
import subprocess

from mission_control_worker import Worker, ROOT

SOCKET=ROOT/".run/identity-controls.sock"
STUDY=ROOT/"runs/mission-v6"


class IdentityWorker(Worker):
    def __init__(self):
        super().__init__(study=STUDY)

    def child(self,item,extra=()):
        environment={"HOME":str(Path.home()),"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","PYTHONNOUSERSITE":"1"}
        process=subprocess.Popen(["/usr/bin/python3",str(ROOT/"isolation/identity_visitor.py"),item["control_id"],*extra],cwd=ROOT,env=environment,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
        timed_out=False
        try:stdout,stderr=process.communicate(timeout=300)
        except subprocess.TimeoutExpired:
            timed_out=True;os.killpg(process.pid,signal.SIGTERM)
            try:stdout,stderr=process.communicate(timeout=10)
            except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);stdout,stderr=process.communicate(timeout=5)
        return {"returncode":process.returncode,"stdout":stdout[:150000],"stderr":stderr[:4000],"time_limited":timed_out}

    def request(self,data):
        op=data.get("operation")
        if op=="status":return {**super().request(data),"worker_version":2,"study":"mission-v6","plan_sha256":hashlib.sha256((STUDY/"plan.json").read_bytes()).hexdigest()}
        if op in ("browser_open","browser_close"):return super().request(data)
        item=self.controls.get(data.get("control_id"))
        if item is None:raise ValueError("Unknown registered visitor")
        if op=="human_reader":
            if item["actor"]!="human":raise ValueError("Wrong visitor role")
            return self.child(item,("--reader-only",))
        if op!="visit" or item["actor"] in ("human","artex"):raise ValueError("Unsupported fixed operation")
        background=None
        if item["actor"]=="background_model":
            # The model owner is a sibling of the scripted HTTP visitor, not an
            # ancestor. A same-IP shortcut must not classify this as an LLM actor.
            background=self.child(item,("--background-only",))
        return {"visitor":self.child(item),"separate_background_model":background}


def main():
    worker=IdentityWorker();SOCKET.parent.mkdir(mode=0o700,exist_ok=True)
    if SOCKET.exists() or SOCKET.is_symlink():
        info=SOCKET.lstat()
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid!=os.getuid():raise SystemExit("Refusing to replace an unknown socket")
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            try:
                probe.connect(str(SOCKET));probe.sendall(b'{"operation":"status"}\n')
                response=b""
                while b"\n" not in response and len(response)<65536:
                    block=probe.recv(4096)
                    if not block:break
                    response+=block
            except ConnectionRefusedError:
                if SOCKET.lstat().st_ino!=info.st_ino:raise SystemExit("Socket changed during inspection")
                SOCKET.unlink()
            else:raise SystemExit("An identity worker is already running")
    server=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);server.bind(str(SOCKET));os.chmod(SOCKET,0o600);server.listen(2);server.settimeout(1)
    inode=SOCKET.stat().st_ino;stop={"value":False}
    def stopping(*_):stop["value"]=True
    signal.signal(signal.SIGINT,stopping);signal.signal(signal.SIGTERM,stopping)
    print("Ready: v6 independent-identity visitor worker. Keep this terminal open.",flush=True)
    try:
        while not stop["value"]:
            try:connection,_=server.accept()
            except socket.timeout:continue
            with connection:
                connection.settimeout(5)
                try:
                    worker.authenticate(connection);raw=b""
                    while b"\n" not in raw and len(raw)<=4096:
                        block=connection.recv(4096)
                        if not block:break
                        raw+=block
                    if len(raw)>4096:raise ValueError("Oversized request")
                    response={"ok":True,"result":worker.request(json.loads(raw))}
                except Exception as error:response={"ok":False,"error":type(error).__name__+": "+str(error)}
                try:connection.sendall(json.dumps(response).encode()+b"\n")
                except (BrokenPipeError,ConnectionResetError):pass
    finally:
        worker.close_browser();server.close()
        if SOCKET.exists() and SOCKET.stat().st_ino==inode:SOCKET.unlink()


if __name__=="__main__":main()
