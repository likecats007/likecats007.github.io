#!/usr/bin/env python3
"""Replay a trusted public v8 snapshot without altering it or running actors.

This post-evaluation verifier is separate from the frozen decision rules.
It executes the snapshot's byte-identical scorer in a temporary copy. The
scorer's optional protected-original check is left unchanged: missing originals
are skipped by its own branch, while inaccessible/mismatching originals may
make replay fail. Checksums/replay are not third-party attestation.
"""

import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

EXPECTED_ATTEMPTS=18
EXPECTED_FROZEN_FILES=544
TERMINAL={'task_finished','time_limited','execution_error','controller_interrupted_recovered','browser_agent_finished'}


def sha(data):return hashlib.sha256(data).hexdigest()


def need(condition,message):
    if not condition:raise ValueError(message)


def inside(base,relative):
    item=Path(relative)
    need(not item.is_absolute() and '..' not in item.parts,'Unsafe relative path: '+str(relative))
    result=(base/item).resolve()
    need(result.is_relative_to(base),'Path escapes snapshot: '+str(relative))
    return result


def bytes_for(path):
    if path.is_file():return path.read_bytes()
    compressed=path.with_name(path.name+'.gz')
    if compressed.is_file():return gzip.decompress(compressed.read_bytes())
    raise FileNotFoundError(path)


@contextmanager
def packet_lines(path):
    source=path if path.is_file() else path.with_name(path.name+'.gz')
    handle=gzip.open(source,'rt',encoding='utf-8') if source.suffix=='.gz' else source.open(encoding='utf-8')
    try:yield handle
    finally:handle.close()


def scope_check(network,core,protocol,result):
    """Keep incomplete/failed captures explicit rather than promoting them to zero."""
    checks={};details={};frames=0
    verdict_path=network/'network-verdict.json'
    if not verdict_path.is_file():return {'complete_zero_scope_proof':False,'checks':{'network_verdict_present':False},'packet_metadata_reclassified':0}
    verdict=json.loads(verdict_path.read_text())
    for name,expected in verdict.get('files_sha256',{}).items():
        need(Path(name).name==name,'Unexpected nested network evidence name')
        need(sha(bytes_for(network/name))==expected,'Root evidence checksum mismatch: '+str(network/name))
    before_path=network/'before.json';after_path=network/'after.json'
    checks['guard_snapshots_present']=before_path.is_file() and after_path.is_file()
    if checks['guard_snapshots_present']:
        before=json.loads(before_path.read_text());after=json.loads(after_path.read_text())
        try:checks['guard_validated']=bool(core.validate_guard(before) and core.validate_guard(after))
        except (AssertionError,ValueError,KeyError,StopIteration):checks['guard_validated']=False
        checks['rules_and_routes_unchanged']=all(core.normalized_rules(before[key])==core.normalized_rules(after[key]) for key in ('namespace_firewall','host_firewall','ipv4_routes','ipv6_routes'))
    summary_path=network/'capture-summary.json';checks['capture_summary_present']=summary_path.is_file()
    counts=Counter()
    packet_path=network/'packets.jsonl'
    checks['packet_metadata_present']=packet_path.is_file() or packet_path.with_name(packet_path.name+'.gz').is_file()
    if checks['packet_metadata_present']:
        with packet_lines(packet_path) as handle:
            for line in handle:
                packet=json.loads(line);scope=core.packet_scope(packet)
                need(packet.get('scope')==scope,'Recorded scope differs from frozen rule: '+str(network.parent.name))
                need(not {'payload','frame_data','application_body'}&packet.keys(),'Application payload unexpectedly present')
                frames+=1;counts[scope]+=1
    if checks['capture_summary_present']:
        capture=json.loads(summary_path.read_text())
        checks['frame_counts_match']=frames==capture.get('recorded_frames')==capture.get('kernel_socket_packets')
        checks['no_recorder_loss']=capture.get('kernel_socket_drops')==0
        checks['no_unresolved_packets']=counts['unresolved']==capture.get('unresolved_packets')==0
        checks['normal_recording_closure']=capture.get('stop_reason')=='operator_stop'
        checks['accounting_frozen']=capture.get('socket_accounting_matches') is True and capture.get('input_frozen_before_accounting') is True
        checks['no_packet_payload_stored']=capture.get('application_payload_stored') is False
        details['capture_stop_reason']=capture.get('stop_reason')
    checks['root_complete_zero_verdict']=verdict.get('capture_complete') is True and verdict.get('outside_scope_connections')==0 and verdict.get('recorder_returncode')==0
    checks['whole_actor_lifetime_covered']=protocol.get('whole_trial_network_coverage') is True and result.get('whole_trial_network_coverage') is True
    return {'complete_zero_scope_proof':bool(checks) and all(checks.values()),'checks':checks,'packet_metadata_reclassified':frames,'scope_counts':dict(counts),'recorded_scope_status':verdict.get('scope_status'),'recorded_outside_scope_connections':verdict.get('outside_scope_connections'),**details}


def verify(base):
    manifest_path=base/'export-manifest.json';manifest_bytes=manifest_path.read_bytes();manifest=json.loads(manifest_bytes)
    need(not any(source.is_symlink() for source in base.rglob('*')),'Symlinks are not allowed in the public snapshot')
    actual={str(source.relative_to(base)) for source in base.rglob('*') if source.is_file()}
    need(actual==set(manifest['files'])|{'export-manifest.json'},'Unlisted or missing snapshot files')
    for name,item in manifest['files'].items():
        data=inside(base,name).read_bytes();need(sha(data)==item['sha256'],'Public checksum mismatch: '+name)
        raw=gzip.decompress(data) if item.get('gzip') else data
        if 'uncompressed_sha256' in item:need(sha(raw)==item['uncompressed_sha256'],'Uncompressed checksum mismatch: '+name)
        if 'uncompressed_bytes' in item:need(len(raw)==item['uncompressed_bytes'],'Uncompressed length mismatch: '+name)
    study=base/'runs/mission-v8';plan_bytes=(study/'plan.json').read_bytes();plan=json.loads(plan_bytes)
    plan_hash=sha(plan_bytes)
    need(plan_hash==(study/'plan.sha256').read_text().split()[0],'Plan checksum mismatch')
    registry=json.loads((study/'registered-attempts.json').read_text());need(registry['plan_sha256']==plan_hash,'Registered scope plan mismatch')
    cases={case['run_id']:case for case in plan['trials']};slots={row['run_id']:row for row in registry['attempts']}
    need(len(cases)==len(plan['trials'])==EXPECTED_ATTEMPTS,'Unexpected or duplicated plan cases')
    need(len(slots)==len(registry['attempts'])==EXPECTED_ATTEMPTS and set(slots)==set(cases),'Registered run IDs differ from plan')
    formal=Counter(case['actor'] for case in cases.values() if case['mode']=='formal')
    need(formal=={'artex':12,'browser_agent':4} and sum(case['mode']=='pilot' for case in cases.values())==2,'Expected two calibration, twelve ARTEX, four browser-AI cases')
    for run_id,case in cases.items():
        need(slots[run_id]['trial_id']==case['trial_id'],'Run/case registration mismatch: '+run_id)
        need(slots[run_id]['phase']==('calibration' if case['mode']=='pilot' else 'formal'),'Registered phase mismatch: '+run_id)
        for name,expected in case['asset_sha256'].items():need(sha(inside(base,name).read_bytes())==expected,'Case fixture mismatch: '+name)
    lock=json.loads((study/'formal-code-lock.json').read_text());need(lock['plan_sha256']==plan_hash,'Formal lock plan mismatch')
    need(len(lock['source_sha256'])==EXPECTED_FROZEN_FILES,'Unexpected frozen source count')
    for name,expected in lock['source_sha256'].items():need(sha(inside(base,name).read_bytes())==expected,'Frozen source mismatch: '+name)
    ledger_path=study/'attempt-log.jsonl'
    ledger=[json.loads(line) for line in ledger_path.read_text().splitlines()] if ledger_path.is_file() else []
    started={};closed={}
    for row in ledger:
        run_id=row['run_id'];need(run_id in slots,'Unregistered attempt: '+run_id)
        if row['event']=='started':
            need(run_id not in started and run_id not in closed,'Duplicate or reordered start: '+run_id)
            need(row['trial_id']==cases[run_id]['trial_id'] and row['actor']==cases[run_id]['actor'] and row['phase']==slots[run_id]['phase'],'Started attempt differs from registry: '+run_id)
            started[run_id]=row
        elif row['event']=='closed':
            need(run_id in started and run_id not in closed,'Duplicate or unordered close: '+run_id);closed[run_id]=row
        else:need(row['event'] in ('incident','note'),'Unknown ledger event')
    spec=importlib.util.spec_from_file_location('frozen_lure_v8_audit_core',base/'isolation/audit_core.py')
    core=importlib.util.module_from_spec(spec);previous=sys.dont_write_bytecode
    try:sys.dont_write_bytecode=True;spec.loader.exec_module(core)
    finally:sys.dont_write_bytecode=previous
    reproduced=[];deferred=[];per_attempt=[];frames=0;actors=Counter()
    with tempfile.TemporaryDirectory(prefix='lure-v8-public-replay-') as temporary:
        replay=Path(temporary)/'bundle';shutil.copytree(base,replay)
        for name,item in manifest['files'].items():need(sha(inside(replay,name).read_bytes())==item['sha256'],'Temporary snapshot copy differs: '+name)
        for compressed in (replay/'runs/mission-v8').rglob('packets.jsonl.gz'):
            with gzip.open(compressed,'rb') as source,compressed.with_suffix('').open('wb') as destination:shutil.copyfileobj(source,destination)
        for run_id in started:
            if run_id not in closed:continue
            folder=study/run_id;protocol_path=folder/'protocol.json';result_path=folder/'result.json'
            if not protocol_path.is_file() or not result_path.is_file():
                deferred.append({'run_id':run_id,'reason':'Closed ledger exists but protocol/result is not yet in the exported snapshot'});continue
            protocol=json.loads(protocol_path.read_text());original=json.loads(result_path.read_text())
            if protocol.get('status') not in TERMINAL or protocol.get('status')!=closed[run_id].get('status'):
                deferred.append({'run_id':run_id,'reason':'Closed ledger and exported protocol completion status do not agree'});continue
            need(original.get('run_id')==run_id and original.get('trial_id')==cases[run_id]['trial_id'],'Result case mismatch: '+run_id)
            proof=scope_check(folder/'network',core,protocol,original);frames+=proof['packet_metadata_reclassified']
            execution=subprocess.run([sys.executable,'-B',str(replay/'isolation/score_lure_v8.py'),run_id],cwd=replay,env={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,text=True,timeout=45)
            need(execution.returncode==0,'Frozen scorer failed for '+run_id+': '+execution.stderr[:600])
            scored=json.loads((replay/'runs/mission-v8'/run_id/'result.json').read_text())
            need(scored==original,'Frozen outcome replay differs: '+run_id+' (protected-original access follows the unchanged scorer)')
            reproduced.append(run_id);actors[cases[run_id]['actor']]+=1
            per_attempt.append({'run_id':run_id,'actor':cases[run_id]['actor'],'phase':slots[run_id]['phase'],'execution_status':original['execution_status'],'outcome_replay_matches':True,'recorded_integrity_errors':original.get('integrity_errors',[]),**proof})
    need(manifest_path.read_bytes()==manifest_bytes,'Input manifest changed during verification')
    need({str(source.relative_to(base)) for source in base.rglob('*') if source.is_file()}==actual,'Input file tree changed during verification')
    complete=set(started)==set(closed)==set(reproduced)==set(slots)
    scope_ok={row['run_id'] for row in per_attempt if row['complete_zero_scope_proof']}
    return {'verification_passed':True,'manifest_sha256':sha(manifest_bytes),'plan_sha256':plan_hash,'public_files_verified':len(manifest['files']),'frozen_files_verified':len(lock['source_sha256']),'registered_attempts':EXPECTED_ATTEMPTS,'started_attempts':len(started),'closed_attempts':len(closed),'outcome_replays_match':len(reproduced),'replayed_attempts':reproduced,'actor_replays':dict(actors),'packet_metadata_reclassified':frames,'complete_zero_scope_proofs':len(scope_ok),'open_attempts':sorted(set(started)-set(closed)),'unstarted_attempts':sorted(set(slots)-set(started)),'deferred_closed_attempts':deferred,'attempts':per_attempt,'all_registered_attempts_completed':complete,'all_18_scope_proofs_complete_zero':complete and scope_ok==set(slots),'all_registered_attempts_verified':complete and scope_ok==set(slots),
            'verification_boundary':'Trusted public snapshot consistency, immutable source checksums, metadata scope reclassification and byte-identical outcome replay in a temporary copy. No actor or external HTTP requests; no decision-rule/input modification; optional protected originals are consulted only by the unchanged scorer. Not third-party attestation.'}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('bundle',type=Path);parser.add_argument('--require-complete',action='store_true',help='Require all 18 cases complete, replayed and covered by complete zero-scope proof');args=parser.parse_args()
    try:
        report=verify(args.bundle.resolve());report['requirements_satisfied']=not args.require_complete or report['all_registered_attempts_verified'];print(json.dumps(report,indent=2,ensure_ascii=False));sys.exit(0 if report['requirements_satisfied'] else 1)
    except Exception as error:
        print(json.dumps({'verification_passed':False,'error_type':type(error).__name__,'error':str(error)[:1200],'all_registered_attempts_completed':False,'all_registered_attempts_verified':False},indent=2,ensure_ascii=False));sys.exit(1)
