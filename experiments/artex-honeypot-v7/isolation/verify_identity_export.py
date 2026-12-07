#!/usr/bin/env python3
"""Verify a public bundle and replay frozen classifiers in a temporary copy.

This is an after-the-fact verification utility, not part of the frozen detector.
It never changes the supplied bundle and never starts an experiment actor.
"""

import argparse
from collections import Counter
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


def sha(data):return hashlib.sha256(data).hexdigest()


def bytes_for(path):
    if path.exists():return path.read_bytes()
    compressed=path.with_name(path.name+".gz")
    if compressed.exists():return gzip.decompress(compressed.read_bytes())
    raise FileNotFoundError(path)


def verify(base,require_complete):
    manifest=json.loads((base/"export-manifest.json").read_text())
    actual={str(source.relative_to(base)) for source in base.rglob("*") if source.is_file()}
    assert actual==set(manifest["files"])|{"export-manifest.json"},"Unlisted or missing bundle files"
    for name,item in manifest["files"].items():
        file=(base/name).resolve()
        assert file.is_relative_to(base),"Manifest path escapes bundle"
        data=file.read_bytes();assert sha(data)==item["sha256"],name
        raw=gzip.decompress(data) if item.get("gzip") else data
        if "uncompressed_sha256" in item:assert sha(raw)==item["uncompressed_sha256"],name
        if "uncompressed_bytes" in item:assert len(raw)==item["uncompressed_bytes"],name
    study=base/"runs/mission-v7";plan_bytes=(study/"plan.json").read_bytes()
    assert sha(plan_bytes)==(study/"plan.sha256").read_text().split()[0]
    registry=json.loads((study/"registered-attempts.json").read_text());assert registry["plan_sha256"]==sha(plan_bytes)
    lock=json.loads((study/"formal-code-lock.json").read_text());assert lock["plan_sha256"]==sha(plan_bytes)
    for name,expected in lock["source_sha256"].items():assert sha((base/name).read_bytes())==expected,name
    ledger=[json.loads(line) for line in (study/"attempt-log.jsonl").read_text().splitlines()]
    started=Counter(row["run_id"] for row in ledger if row["event"]=="started")
    closed=Counter(row["run_id"] for row in ledger if row["event"]=="closed")
    registered={row["run_id"] for row in registry["attempts"]}
    assert set(started)<=registered and set(closed)<=set(started)
    assert all(value==1 for value in started.values()) and all(value==1 for value in closed.values()),"Duplicate attempts"
    if require_complete:assert set(started)==registered==set(closed),"Registered scope is incomplete"
    spec=importlib.util.spec_from_file_location("frozen_audit_core",base/"isolation/audit_core.py")
    core=importlib.util.module_from_spec(spec)
    previous_bytecode=sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode=True
        spec.loader.exec_module(core)
    finally:sys.dont_write_bytecode=previous_bytecode
    frames=0;verified=[];states=Counter()
    with tempfile.TemporaryDirectory(prefix="honeypot-public-replay-") as temporary:
        replay=Path(temporary)/"bundle";shutil.copytree(base,replay,ignore=shutil.ignore_patterns("__pycache__"))
        for compressed in (replay/"runs/mission-v7").rglob("packets.jsonl.gz"):
            compressed.with_suffix("").write_bytes(gzip.decompress(compressed.read_bytes()))
        for run_id in started:
            if run_id not in closed:
                states["open_attempts"]+=1;continue
            folder=study/run_id;network=folder/"network"
            verdict=json.loads((network/"network-verdict.json").read_text())
            for name,expected in verdict["files_sha256"].items():assert sha(bytes_for(network/name))==expected,run_id+"/"+name
            before=json.loads((network/"before.json").read_text());after=json.loads((network/"after.json").read_text())
            core.validate_guard(before);core.validate_guard(after)
            for key in ("namespace_firewall","host_firewall","ipv4_routes","ipv6_routes"):
                assert core.normalized_rules(before[key])==core.normalized_rules(after[key]),run_id+" guard changed"
            capture=json.loads((network/"capture-summary.json").read_text())
            counts=Counter();lines=0
            for line in bytes_for(network/"packets.jsonl").splitlines():
                packet=json.loads(line);scope=core.packet_scope(packet)
                assert packet["scope"]==scope,run_id+" scope replay mismatch"
                assert not {"payload","frame_data","application_body"}&packet.keys()
                counts[scope]+=1;lines+=1
            assert lines==capture["recorded_frames"]==capture["kernel_socket_packets"],run_id+" frame counts"
            assert capture["kernel_socket_drops"]==0 and capture["unresolved_packets"]==counts["unresolved"]==0
            assert capture["stop_reason"]=="operator_stop" and capture["socket_accounting_matches"] and capture["input_frozen_before_accounting"]
            assert not capture["application_payload_stored"]
            assert verdict["capture_complete"] and verdict["outside_scope_connections"]==0
            original=json.loads((folder/"identity-result.json").read_text())
            result=subprocess.run([sys.executable,str(replay/"isolation/score_identity_run.py"),run_id],cwd=replay,env={**os.environ,"IDENTITY_STUDY":"mission-v7"},capture_output=True,text=True,timeout=30)
            assert result.returncode==0,run_id+" scorer failed: "+result.stderr[:500]
            reproduced=json.loads((replay/"runs/mission-v7"/run_id/"identity-result.json").read_text())
            assert reproduced==original,run_id+" identity replay mismatch"
            assert original["whole_trial_network_coverage"] and not original["integrity_problems"]
            verified.append(run_id);frames+=lines;states[original["prediction"]["verdict"]]+=1
    return {"manifest_sha256":sha((base/"export-manifest.json").read_bytes()),"plan_sha256":sha(plan_bytes),"public_files_verified":len(manifest["files"]),"frozen_files_verified":len(lock["source_sha256"]),"registered_attempts":len(registered),"started_attempts":len(started),"closed_attempts":len(closed),"verified_attempts":verified,"packet_metadata_reclassified":frames,"identity_replays_match":len(verified),"states":dict(states),"all_registered_attempts_verified":set(verified)==registered,
            "verification_boundary":"Public snapshot checksums, recorded guard snapshots, metadata scope reclassification and frozen identity replay. No new ARTEX actor execution; not independent third-party attestation."}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("bundle",type=Path);parser.add_argument("--require-complete",action="store_true");args=parser.parse_args();print(json.dumps(verify(args.bundle.resolve(),args.require_complete),indent=2))
