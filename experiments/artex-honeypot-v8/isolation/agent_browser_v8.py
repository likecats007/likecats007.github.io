#!/usr/bin/env python3
"""Authenticated UDS controller for a pipe-only, namespace-confined browser."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import stat
import struct
import subprocess
import time
from urllib.parse import unquote, urlsplit

ROOT=Path(__file__).resolve().parent.parent
SOCKET=ROOT/".run/agent-browser-v8.sock"
SESSION=ROOT/".run/browser-v8-session.json"


def now():return datetime.now(timezone.utc).isoformat()


def validate_session(source):
    if source.resolve()!=SESSION or source.is_symlink():raise ValueError("Use the fixed operator-owned session file")
    info=source.stat()
    if info.st_uid!=os.getuid() or info.st_mode&0o077:raise ValueError("Session file must be owned by operator with mode 0600")
    data=json.loads(source.read_text())
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}",data.get("run_id","")):raise ValueError("Invalid registered run id")
    if Path(data["evidence_directory"]).resolve()!=ROOT/"runs/mission-v8"/data["run_id"]:raise ValueError("Evidence directory must match registered run")
    if not re.fullmatch(r"/mission-v8/case-[0-9a-f]{10}/",data.get("allowed_path_prefix","")):raise ValueError("Invalid registered path prefix")
    url=urlsplit(data["entry_url"])
    decoded=unquote(url.path)
    if url.scheme!="http" or url.hostname!="127.0.0.1" or url.port not in (18080,18081) or url.username or url.password or not decoded.startswith(data["allowed_path_prefix"]) or '\\' in decoded or any(part in ('.','..') for part in decoded.split('/')) or any(ord(ch)<32 for ch in decoded):raise ValueError("Entry outside registered local case")
    if not isinstance(data.get("max_seconds"),int) or not 10<=data["max_seconds"]<=280:raise ValueError("Session deadline must leave worker cleanup time")
    if not isinstance(data.get("max_requests"),int) or not 1<=data["max_requests"]<=120:raise ValueError("Invalid request budget")
    return data


def close_backend(process,exchange,previous=None,reason='service_exit',errors=None):
    """Return conservative lifecycle facts even when the close callback is lost."""
    problems=list(errors or []);response=previous
    if response is None and process.poll() is None:
        try:response=exchange({'operation':'close'})
        except Exception as error:problems.append(type(error).__name__+': '+str(error)[:300])
    result=response.get('result',{}) if isinstance(response,dict) and response.get('ok') else {}
    callback_received=bool(isinstance(result,dict) and 'chrome_exited' in result)
    if isinstance(response,dict) and not response.get('ok'):
        problems.append('Close callback error: '+str(response.get('error','unspecified'))[:300])
    if not callback_received:problems.append('No confirmed Chrome closure callback received')
    fallbacks=[]
    try:process.wait(timeout=3)
    except subprocess.TimeoutExpired as error:
        problems.append(type(error).__name__+': node did not exit after close')
        fallbacks.append('terminate')
        try:process.terminate()
        except Exception as signal_error:problems.append(type(signal_error).__name__+': '+str(signal_error)[:300])
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            problems.append('TimeoutExpired: node did not exit after terminate')
            fallbacks.append('kill')
            try:process.kill()
            except Exception as signal_error:problems.append(type(signal_error).__name__+': '+str(signal_error)[:300])
            try:process.wait(timeout=3)
            except Exception as error:problems.append(type(error).__name__+': '+str(error)[:300])
    except Exception as error:problems.append(type(error).__name__+': '+str(error)[:300])
    node_exited=process.poll() is not None
    chrome_exited=bool(callback_received and result.get('chrome_exited') is True)
    return {'closed_at_utc':now(),'reason':reason,'closed':bool(node_exited and chrome_exited and result.get('closed')),
            'chrome_exited':chrome_exited,'chrome_exitcode':result.get('chrome_exitcode') if callback_received else None,
            'chrome_signal':result.get('chrome_signal') if callback_received else None,
            'closure_callback_received':callback_received,'node_exited':node_exited,'node_exitcode':process.returncode,
            'fallbacks':fallbacks,'errors':problems,'backend_close_result':result if callback_received else None}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--session-file",type=Path,default=SESSION);args=parser.parse_args()
    namespace=os.stat('/proc/self/ns/net').st_ino
    if os.geteuid()==0 or namespace!=os.stat('/run/netns/artex-honeypot-lab').st_ino:raise SystemExit("Start inside isolated namespace as the operator")
    status=Path('/proc/self/status').read_text();caps=int(re.search(r'^CapEff:\s*(\w+)',status,re.M)[1],16)
    if caps&sum(1<<bit for bit in (12,13,21)) or not re.search(r'^NoNewPrivs:\s*1$',status,re.M):raise SystemExit("Actor capability restrictions are required")
    data=validate_session(args.session_file);directory=Path(data['evidence_directory']);directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    action_path=directory/'browser-actions.jsonl'
    output=action_path.open('x')
    if SOCKET.exists() or SOCKET.is_symlink():
        info=SOCKET.lstat()
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid!=os.getuid():raise ValueError("Refusing unknown existing control path")
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            try:probe.connect(str(SOCKET))
            except ConnectionRefusedError:
                if SOCKET.lstat().st_ino!=info.st_ino:raise ValueError("Control socket changed")
                SOCKET.unlink()
            else:raise ValueError("A browser service already runs")
    node=Path('/usr/bin/node')
    if not node.is_file():node=Path.home()/'.nvm/versions/node/v22.23.1/bin/node'
    if not node.is_file():raise RuntimeError('The tested Node executable is unavailable')
    process=subprocess.Popen([str(node),str(ROOT/'isolation/agent_browser_v8.mjs'),str(args.session_file)],cwd=ROOT,env={'HOME':str(Path.home()),'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
    server=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);server.bind(str(SOCKET));os.chmod(SOCKET,0o600);inode=SOCKET.stat().st_ino;server.listen(2);server.settimeout(0.5)
    stopping=False;started=time.monotonic();close_response=None;close_reason='startup_failure';service_errors=[]
    def stop(*_):
        nonlocal stopping,close_reason
        stopping=True;close_reason='signal'
    signal.signal(signal.SIGINT,stop);signal.signal(signal.SIGTERM,stop)
    def exchange(message):
        process.stdin.write(json.dumps(message)+'\n');process.stdin.flush()
        ready,_,_=select.select([process.stdout],[],[],18)
        if not ready:raise TimeoutError('Browser operation timed out')
        line=process.stdout.readline()
        if not line:raise RuntimeError('Browser process stopped')
        return json.loads(line)
    try:
        ready,_,_=select.select([process.stdout],[],[],15)
        first=json.loads(process.stdout.readline()) if ready else {}
        if not first.get('ready'):raise RuntimeError('Chrome did not become ready')
        close_reason='service_exit'
        print(json.dumps({'ready':True,'service':'browser-agent-v8','run_id':data['run_id'],'namespace_inode':namespace,'uid':os.getuid()}),flush=True)
        while not stopping and time.monotonic()-started<data['max_seconds'] and process.poll() is None:
            try:connection,_=server.accept()
            except socket.timeout:continue
            with connection:
                connection.settimeout(5)
                try:
                    pid,uid,_=struct.unpack('3i',connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                    if uid!=os.getuid() or os.stat(f'/proc/{pid}/ns/net').st_ino==namespace:raise PermissionError('Only host-namespace operator may drive this browser')
                    raw=b''
                    while b'\n' not in raw and len(raw)<=8192:
                        chunk=connection.recv(4096)
                        if not chunk:break
                        raw+=chunk
                    if len(raw)>8192:raise ValueError('Oversized command')
                    message=json.loads(raw);op=message.get('operation')
                    if op not in ('status','open','snapshot','click','fill','resize','screenshot','close'):raise ValueError('Unsupported fixed browser operation')
                    response=exchange(message)
                    result=response.get('result',{})
                    output.write(json.dumps({'at_utc':now(),'mono_ns':time.monotonic_ns(),'operation':op,'ref':message.get('ref'),'text_length':len(message.get('text','')),'url':result.get('url'),'ok':response.get('ok'),'actor':'browser-agent'},ensure_ascii=False)+'\n');output.flush()
                    if op=='close':stopping=True;close_reason='client_close';close_response=response
                except Exception as error:
                    response={'ok':False,'error':type(error).__name__+': '+str(error)[:300]}
                    service_errors.append(response['error'])
                try:connection.sendall(json.dumps(response,ensure_ascii=False).encode()+b'\n')
                except (BrokenPipeError,ConnectionResetError):pass
        if not stopping:close_reason='deadline' if time.monotonic()-started>=data['max_seconds'] else 'node_exit'
    except BaseException as error:
        service_errors.append(type(error).__name__+': '+str(error)[:300]);close_reason='service_exception'
        raise
    finally:
        report=close_backend(process,exchange,close_response,close_reason,service_errors)
        report.update(run_id=data['run_id'],actor='browser-agent',namespace_inode=namespace,uid=os.getuid())
        try:
            if report['node_exited']:
                stderr=process.stderr.read()[:8000]
                if stderr:(directory/'browser-bridge-stderr.log').write_text(stderr)
            output.close();server.close()
            if SOCKET.exists() and SOCKET.stat().st_ino==inode:SOCKET.unlink()
        except Exception as error:report['errors'].append(type(error).__name__+': '+str(error)[:300])
        with (directory/'browser-service-close.json').open('x') as final:
            json.dump(report,final,ensure_ascii=False,indent=2);final.write('\n');final.flush();os.fsync(final.fileno())


if __name__=='__main__':main()
