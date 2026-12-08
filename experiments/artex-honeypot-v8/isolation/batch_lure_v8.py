#!/usr/bin/env python3
"""Detached host supervisor: once-only ARTEX tasks and same-attempt recovery."""
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent.parent;STUDY=ROOT/'runs/mission-v8'
NODE=Path.home()/'.nvm/versions/node/v22.23.1/bin/node'
STATE=ROOT/'.run/lure-v8-batch.json'


def now():return datetime.now(timezone.utc).isoformat()
def save(data):
    temp=STATE.with_suffix('.pending.json');temp.write_text(json.dumps(data,indent=2)+'\n');temp.replace(STATE)


def worker():
    if not (STUDY/'formal-code-lock.json').exists():raise ValueError('Freeze formal code before batch')
    plan=json.loads((STUDY/'plan.json').read_text());cases=[x for x in plan['trials'] if x['mode']=='formal' and x['actor']=='artex']
    state={'supervisor_pid':os.getpid(),'started_at_utc':now(),'status':'running','completed':[]};save(state)
    for case in cases:
        run=case['run_id'];folder=STUDY/run;state['current_run']=run;save(state)
        protocol=folder/'protocol.json'
        if protocol.exists():
            original=json.loads(protocol.read_text())
            if original.get('closed_at_utc'):
                state['completed'].append(run);save(state);continue
            command=[str(NODE),str(ROOT/'isolation/recover_lure_v8.mjs'),run]
        else:command=[str(NODE),str(ROOT/'isolation/run_mission_trial.mjs'),run,case['trial_id'],'300','mission-v8']
        log=(STUDY/(run+'-controller.log')).open('a')
        process=subprocess.Popen(command,cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        try:returncode=process.wait(timeout=465)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:returncode=process.wait(timeout=8)
            except subprocess.TimeoutExpired:process.kill();returncode=process.wait(timeout=5)
        log.close()
        if not protocol.exists():raise RuntimeError('No protocol after controller: '+run)
        original=json.loads(protocol.read_text())
        if not original.get('closed_at_utc'):
            recovery=(STUDY/(run+'-recovery.log')).open('a')
            result=subprocess.run([str(NODE),str(ROOT/'isolation/recover_lure_v8.mjs'),run,str(returncode if returncode>=0 else 128-returncode)],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=recovery,stderr=subprocess.STDOUT,timeout=180,start_new_session=True);recovery.close()
            if result.returncode:raise RuntimeError('Recovery failed; do not overlap actors: '+run)
        scored=subprocess.run([sys.executable,str(ROOT/'isolation/score_lure_v8.py'),run],cwd=ROOT,capture_output=True,text=True,timeout=45)
        (folder/'scoring-output.log').write_text(scored.stdout+scored.stderr)
        if scored.returncode:raise RuntimeError('Scoring failed: '+run)
        subprocess.run([sys.executable,str(ROOT/'isolation/summarize_lure_v8.py')],cwd=ROOT,stdout=subprocess.DEVNULL,check=True)
        state['completed'].append(run);state['last_result']=json.loads(scored.stdout);save(state)
    state['status']='completed';state['closed_at_utc']=now();state['current_run']=None;save(state)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--worker',action='store_true');args=parser.parse_args()
    if args.worker:
        try:worker()
        except Exception as error:
            state=json.loads(STATE.read_text()) if STATE.exists() else {};state.update(status='supervisor_error',error=repr(error),closed_at_utc=now());save(state);raise
    else:
        if STATE.exists():
            old=json.loads(STATE.read_text())
            if old.get('status')=='running':
                try:os.kill(old['supervisor_pid'],0)
                except ProcessLookupError:pass
                else:raise SystemExit('A batch is already running')
        output=(STUDY/'batch-supervisor.log').open('a')
        process=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--worker'],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,start_new_session=True);output.close();print(json.dumps({'detached_supervisor_pid':process.pid}))
