#!/usr/bin/env python3
"""Freeze the new factorial study after calibration, preserving older snapshots."""
import json
from pathlib import Path
from datetime import datetime,timezone
import hashlib

from audit_client import request as audit
from export_lure_v8 import SOURCES

ROOT=Path(__file__).resolve().parent.parent;STUDY=ROOT/'runs/mission-v8'
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    lock=STUDY/'formal-code-lock.json'
    if lock.exists():raise ValueError('Never overwrite formal lock')
    ledger=[json.loads(line) for line in (STUDY/'attempt-log.jsonl').read_text().splitlines()]
    if any(row['run_id'].startswith('formal-') for row in ledger):raise ValueError('Formal execution already began')
    for run_id in ('pilot-001','pilot-002'):
        result=json.loads((STUDY/run_id/'result.json').read_text())
        if not result['whole_trial_network_coverage'] or result['integrity_errors']:raise ValueError('Calibration capture invalid: '+run_id)
    status=audit('status')
    if status['active_run']:raise ValueError('Recorder is busy')
    for name,want in status['code_sha256'].items():
        if sha(ROOT/'isolation'/name)!=want:raise ValueError('Protected code differs: '+name)
    files=[ROOT/'isolation'/name for name in SOURCES]+[ROOT/'serve.py',STUDY/'plan.json',STUDY/'registered-attempts.json',ROOT/'assets/morrow-v8.css',ROOT/'assets/morrow-v8.js']
    files.extend(path for path in (ROOT/'isolation/vendor').rglob('*') if path.is_file() and '__pycache__' not in path.parts)
    for case in json.loads((STUDY/'plan.json').read_text())['trials']:files.extend(ROOT/name for name in case['asset_sha256'])
    data={'frozen_at_utc':datetime.now(timezone.utc).isoformat(),'plan_sha256':sha(STUDY/'plan.json'),'source_sha256':{str(path.relative_to(ROOT)):sha(path) for path in sorted(set(files))},'protected_sensor_sha256':status['code_sha256'],'note':'Only future formal runs use this fixed UI and decision rules. No human cohort and no universal LLM identity claim.'}
    lock.write_text(json.dumps(data,indent=2)+'\n');print(json.dumps({'frozen_files':len(data['source_sha256'])}))


if __name__=='__main__':main()
