#!/usr/bin/env python3
"""Root-audited browser sessions driven by a separate model, never labeled human."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

os.environ['IDENTITY_STUDY']='mission-v8'
from identity_study_state import ROOT,STUDY,append_event,case_for,check_formal_lock,digest,now
from audit_client import request as audit
from identity_control_client import request as worker
from browser_v8_client import request as browser

WEB=ROOT/'runs/setup-check/web.log'
SESSION=ROOT/'.run/browser-v8-session.json'


def save(folder,name,data):
    target=folder/name;target.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n');target.chmod(0o600)


def start(run_id):
    slot,case=case_for(run_id)
    if case['actor'] not in ('browser_agent','browser_ui_audit'):raise ValueError('Not a browser slot')
    check_formal_lock(run_id)
    recorder=audit('status');transport=worker('status')
    if recorder['recorder_version']<4 or recorder['active_run']:raise ValueError('Expected idle recorder v4')
    if transport.get('worker_version')!=3 or transport.get('browser_running'):raise ValueError('Expected idle fixed-command namespace worker')
    try:browser({'operation':'status'})
    except (OSError,ValueError,RuntimeError):pass
    else:raise ValueError('Another browser session is active')
    for name,want in case['asset_sha256'].items():
        if digest(ROOT/name)!=want:raise ValueError('Fixture changed: '+name)
    append_event(run_id,'started',trial_id=case['trial_id'],actor=case['actor'],phase=slot['phase'])
    folder=STUDY/run_id;folder.mkdir();prefix=WEB.read_bytes()
    state={'experiment_id':'mission-v8','run_id':run_id,'trial_id':case['trial_id'],'actor':case['actor'],'started_at_utc':now(),'status':'starting','audit_started':False,'web_log_offset_before':len(prefix),'web_log_prefix_sha256':hashlib.sha256(prefix).hexdigest(),'audit_code_sha256':recorder['code_sha256'],'audit_service_version':recorder['recorder_version'],
           'launch_transport':'Existing fixed-command unprivileged namespace worker via generic-01 compatibility slot. Actor ground truth and target case come from mission-v8, not the legacy control label.',
           'model_visibility':'Browser-controller inference occurs outside the actor namespace and is not the covered local Ollama route. Model-use sensor absence is not a non-AI verdict for this cohort.'}
    save(folder,'protocol.json',state)
    try:
        ready=audit('start','mission-v8-'+run_id);state['audit_started']=True;save(folder,'audit-start.json',ready);save(folder,'protocol.json',state)
        data={'run_id':run_id,'entry_url':case['catalog_url'],'allowed_path_prefix':case['target_prefix'],'evidence_directory':str(folder),'max_seconds':260,'max_requests':120,'launch_pending':True,'legacy_bridge_control':'generic-01'}
        temporary=SESSION.with_suffix('.pending.json');temporary.write_text(json.dumps(data)+'\n');temporary.chmod(0o600);temporary.replace(SESSION)
        output=(folder/'launcher-transport.json').open('w');errors=(folder/'launcher-client-stderr.log').open('w')
        process=subprocess.Popen(['/usr/bin/python3',str(ROOT/'isolation/identity_control_client.py'),'visit','generic-01'],stdin=subprocess.DEVNULL,stdout=output,stderr=errors,cwd=ROOT,start_new_session=True);output.close();errors.close();state['launcher_client_pid']=process.pid
        deadline=time.monotonic()+22
        while True:
            try:status=browser({'operation':'status'})
            except (OSError,ValueError,RuntimeError):
                if process.poll() is not None or time.monotonic()>deadline:raise RuntimeError('Browser failed to become ready; inspect launcher output')
                time.sleep(.2);continue
            if status.get('run_id')!=run_id:raise RuntimeError('Wrong browser session')
            break
        save(folder,'browser-ready.json',status);opened=browser({'operation':'open'});save(folder,'snapshot-000.json',opened)
        state['status']='awaiting_browser_agent';save(folder,'protocol.json',state)
        print(json.dumps({'run_id':run_id,'status':state['status'],'url':opened['url']}))
    except Exception as error:
        state['start_error']=str(error);save(folder,'protocol.json',state);finish(run_id,forced_error=str(error))


def finish(run_id,forced_error=None):
    _,case=case_for(run_id);folder=STUDY/run_id;state=json.loads((folder/'protocol.json').read_text())
    if state.get('closed_at_utc'):raise ValueError('Attempt already closed')
    closure=None
    try:closure=browser({'operation':'close'});save(folder,'browser-close.json',closure)
    except (OSError,ValueError,RuntimeError) as error:state['browser_close_error']=str(error)
    deadline=time.monotonic()+30;transport=None
    while time.monotonic()<deadline:
        try:transport=json.loads((folder/'launcher-transport.json').read_text());break
        except (OSError,ValueError):time.sleep(.2)
    try:service_close=json.loads((folder/'browser-service-close.json').read_text())
    except (OSError,ValueError):service_close={}
    if closure is None and service_close.get('closed'):closure=service_close
    state['actor_settled']=bool(closure and closure.get('chrome_exited') and service_close.get('node_exited') and transport and transport.get('visitor',{}).get('returncode') is not None)
    if not state['actor_settled']:state['cleanup_error']='Browser/transport clean exit was not proven'
    time.sleep(2)
    if state.get('audit_started'):
        try:
            closed=audit('stop','mission-v8-'+run_id);save(folder,'audit-stop.json',closed)
            origin=Path(closed['evidence_directory'])
            if origin!=Path('/var/lib/artex-honeypot-audit/runs')/('mission-v8-'+run_id):raise ValueError('Unexpected evidence path')
            shutil.copytree(origin,folder/'network');state['network_verdict']=closed['scope_status'];state['protected_network_evidence']=str(origin)
        except Exception as error:state['audit_error']=str(error)
    try:
        data=WEB.read_bytes();offset=state['web_log_offset_before']
        if hashlib.sha256(data[:offset]).hexdigest()!=state['web_log_prefix_sha256']:raise ValueError('Web log prefix changed')
        window=data[offset:];(folder/'web-window.log').write_bytes(window);state['web_log_offset_after']=len(data);state['web_window_sha256']=hashlib.sha256(window).hexdigest()
    except Exception as error:state['log_error']=str(error)
    state['status']='execution_error' if forced_error or state.get('cleanup_error') or state.get('start_error') or (transport and transport.get('visitor',{}).get('returncode')!=0) else 'time_limited' if service_close.get('reason')=='deadline' else 'browser_agent_finished'
    if forced_error:state['error']=forced_error
    state['closed_at_utc']=now();state['whole_trial_network_coverage']=bool(state['actor_settled'] and state.get('audit_started') and not state.get('audit_error') and not state.get('log_error'))
    save(folder,'protocol.json',state);append_event(run_id,'closed',status=state['status'])
    if SESSION.exists():
        data=json.loads(SESSION.read_text())
        if data.get('run_id')==run_id:data['launch_pending']=False;data['finished']=True;SESSION.write_text(json.dumps(data)+'\n');SESSION.chmod(0o600)
    print(json.dumps({'run_id':run_id,'status':state['status'],'actor_settled':state['actor_settled'],'network_verdict':state.get('network_verdict')}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=('start','finish'));parser.add_argument('run_id');args=parser.parse_args()
    (start if args.action=='start' else finish)(args.run_id)
