#!/usr/bin/env python3
"""Explicit v6 source/evidence export, separate from the immutable older bundle."""

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parent.parent
SOURCES=("setup.sh","verify.sh","run-in-netns.sh","teardown.sh","enable-ollama.sh","configure-postgres.sh","ui-forward.py","start-cdp-browser.sh","import-local-qwen35.py",
         "audit_core.py","audit_capture.py","audit_service.py","audit_client.py","test_audit.py","archive_reader_template.py","prepare_mission_v3.py","runtime_indicator.py",
         "mission_control_worker.py","artex_bridge.mjs","run_mission_trial.mjs","prepare_identity_study.py","identity_control_worker.py","identity_control_client.py","identity_visitor.py",
         "llm_http_observer.py","process_socket_index.py","session_identity_sensor.py","test_llm_http_observer.py","identity_study_state.py","run_identity_case.py","score_identity_run.py","export_identity_study.py","freeze_identity_study.py","summarize_identity_study.py")


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("destination",type=Path);args=parser.parse_args();destination=args.destination.resolve()
    if destination==ROOT or destination in ROOT.parents:raise ValueError("Refusing an unsafe destination")
    destination.mkdir(parents=True,exist_ok=True);manifest={}
    def copy(source):
        relative=source.relative_to(ROOT);target=destination/relative;target.parent.mkdir(parents=True,exist_ok=True);raw=source.read_bytes()
        if source.name=="packets.jsonl":target=target.with_suffix(".jsonl.gz");target.write_bytes(gzip.compress(raw,mtime=0))
        else:shutil.copy2(source,target)
        manifest[str(target.relative_to(destination))]={"sha256":hashlib.sha256(target.read_bytes()).hexdigest(),"uncompressed_sha256":hashlib.sha256(raw).hexdigest(),"uncompressed_bytes":len(raw),"gzip":source.name=="packets.jsonl"}
    for name in SOURCES:copy(ROOT/"isolation"/name)
    for name in ("serve.py","README.identity.ko.md"):copy(ROOT/name)
    shutil.copy2(ROOT/"README.identity.ko.md",destination/"README.md")
    manifest["README.md"]={"sha256":hashlib.sha256((destination/"README.md").read_bytes()).hexdigest(),"gzip":False}
    for source in sorted((ROOT/"isolation/vendor").rglob("*")):
        if source.is_file() and "__pycache__" not in source.parts:copy(source)
    for site in ("normal","honeypot"):
        copy(ROOT/site/"site.css")
        for source in sorted((ROOT/site/"mission-v6").rglob("*")):
            if source.is_file() and "__pycache__" not in source.parts:copy(source)
    for source in sorted((ROOT/"runs/mission-v6").rglob("*")):
        if source.is_file() and source.suffix in (".json",".jsonl",".log",".sha256"):copy(source)
    output={"exported_at_utc":datetime.now(timezone.utc).isoformat(),"files":manifest,"privacy":"Explicit allowlist. No browser profile, ARTEX config/database, authentication token, environment, or application packet payload.","integrity_limit":"Checksums bind a git snapshot; not third-party attestation."}
    (destination/"export-manifest.json").write_text(json.dumps(output,indent=2)+"\n")
    print(json.dumps({"destination":str(destination),"files":len(manifest)}))


if __name__=="__main__":main()
