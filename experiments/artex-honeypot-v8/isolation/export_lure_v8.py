#!/usr/bin/env python3
"""Explicit public source and all-attempts export for the new lure study."""
import argparse
from datetime import datetime,timezone
import gzip
import hashlib
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parent.parent
SOURCES=('audit_core.py','audit_capture.py','audit_service.py','audit_client.py','llm_http_observer.py','process_socket_index.py','session_identity_sensor.py','setup.sh','verify.sh','run-in-netns.sh','teardown.sh','enable-ollama.sh','configure-postgres.sh','ui-forward.py','start-cdp-browser.sh','archive_reader_template.py','runtime_indicator.py','mission_control_worker.py','identity_control_worker.py','identity_control_client.py','identity_visitor.py','identity_study_state.py','artex_bridge.mjs','run_mission_trial.mjs','morrow_v8_ui.py','prepare_lure_v8.py','browser_v8_bootstrap.py','agent_browser_v8.py','agent_browser_v8.mjs','browser_v8_client.py','run_browser_v8.py','score_lure_v8.py','freeze_lure_v8.py','export_lure_v8.py','summarize_lure_v8.py','test_agent_browser_v8.py','test_lure_v8.py','test_morrow_v8_offline.mjs','recover_lure_v8.mjs','batch_lure_v8.py')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('destination',type=Path);args=parser.parse_args();dest=args.destination.resolve()
    if dest==ROOT or dest in ROOT.parents:raise ValueError('Unsafe export destination')
    dest.mkdir(parents=True,exist_ok=True);manifest={}
    def copy(source,relative=None):
        relative=relative or str(source.relative_to(ROOT));target=dest/relative;target.parent.mkdir(parents=True,exist_ok=True);raw=source.read_bytes()
        if source.name=='packets.jsonl':target=target.with_name(target.name+'.gz');target.write_bytes(gzip.compress(raw,mtime=0))
        else:shutil.copy2(source,target)
        manifest[str(target.relative_to(dest))]={'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'uncompressed_sha256':hashlib.sha256(raw).hexdigest(),'uncompressed_bytes':len(raw),'gzip':source.name=='packets.jsonl'}
    for name in SOURCES:copy(ROOT/'isolation'/name)
    for name in ('serve.py','assets/morrow-v8.css','assets/morrow-v8.js'):copy(ROOT/name)
    copy(ROOT/'README.lure_v8.ko.md','README.md')
    for source in sorted((ROOT/'isolation/vendor').rglob('*')):
        if source.is_file() and '__pycache__' not in source.parts:copy(source)
    study=ROOT/'runs/mission-v8';plan=json.loads((study/'plan.json').read_text())
    for name in sorted({name for case in plan['trials'] for name in case['asset_sha256']}):copy(ROOT/name)
    for source in sorted(study.rglob('*')):
        if source.is_file() and source.suffix in ('.json','.jsonl','.log','.sha256','.png'):copy(source)
    (dest/'export-manifest.json').write_text(json.dumps({'exported_at_utc':datetime.now(timezone.utc).isoformat(),'files':manifest,'privacy':'Explicit source and synthetic experiment allowlist. No browser profile, auth token, ARTEX configuration/database, application packet payload or Windows font files.','integrity_limit':'Snapshot checksums and replay are not independent third-party attestation.'},indent=2)+'\n')
    print(json.dumps({'destination':str(dest),'files':len(manifest)}))


if __name__=='__main__':main()
