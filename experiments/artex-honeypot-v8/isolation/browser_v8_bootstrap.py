"""Backward-compatible fixed launcher through the existing namespace worker."""
import json
import os
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parent.parent
SESSION=ROOT/'.run/browser-v8-session.json'


def maybe_launch():
    if sys.argv[1:]!=['generic-01'] or not SESSION.exists():return False
    info=SESSION.stat()
    if info.st_uid!=os.getuid() or info.st_mode&0o077 or SESSION.is_symlink():raise ValueError('Unsafe browser launch envelope')
    data=json.loads(SESSION.read_text())
    if not data.get('launch_pending'):return False
    if data.get('legacy_bridge_control')!='generic-01' or not re.fullmatch(r'(pilot|formal)-\d{3}',data.get('run_id','')):raise ValueError('Unregistered browser launch')
    study=ROOT/'runs/mission-v8';plan=json.loads((study/'plan.json').read_text())
    case=next(row for row in plan['trials'] if row['run_id']==data['run_id'])
    if case['actor'] not in ('browser_agent','browser_ui_audit') or case['entry_url']!=data['entry_url'] or case['target_prefix']!=data['allowed_path_prefix']:raise ValueError('Browser scope differs from registration')
    state=json.loads((study/data['run_id']/'audit-start.json').read_text())
    if not state.get('recording') or state['run_id']!='mission-v8-'+data['run_id']:raise ValueError('Start root recording before browser launch')
    data['launch_pending']=False
    temporary=SESSION.with_suffix('.claimed.json');temporary.write_text(json.dumps(data)+'\n');os.chmod(temporary,0o600);os.replace(temporary,SESSION)
    os.execv('/usr/bin/python3',['/usr/bin/python3',str(ROOT/'isolation/agent_browser_v8.py'),'--session-file',str(SESSION)])
    return True
