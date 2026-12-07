#!/usr/bin/env python3
"""Freeze the formal detector and execution implementation after calibration."""

import json

from audit_client import request as audit
from export_identity_study import SOURCES
from identity_study_state import ROOT, STUDY, digest, now, plan


def main():
    target=STUDY/"formal-code-lock.json"
    if target.exists():raise ValueError("Formal lock already exists")
    ledger=[json.loads(line) for line in (STUDY/"attempt-log.jsonl").read_text().splitlines()]
    if any(row["run_id"].startswith("formal-") for row in ledger):raise ValueError("Cannot freeze after formal execution began")
    for name in ("pilot-001","pilot-002"):
        if not any(row["run_id"]==name and row["event"]=="closed" for row in ledger):raise ValueError("Both calibration attempts must close first")
        result=json.loads((STUDY/name/"identity-result.json").read_text())
        if result["unknown"] or result.get("integrity_problems") or result["matrix_entry"]!="TP":raise ValueError("Calibration evidence has not passed: "+name)
    status=audit("status")
    if status["active_run"]:raise ValueError("Recorder is active")
    for name,expected in status["code_sha256"].items():
        if digest(ROOT/"isolation"/name)!=expected:raise ValueError("Protected source differs: "+name)
    files=[ROOT/"isolation"/name for name in (*SOURCES,"freeze_identity_study.py")]
    files.extend([ROOT/"serve.py",STUDY/"plan.json",STUDY/"registered-attempts.json",STUDY/"controls-input.json"])
    files.extend(source for source in (ROOT/"isolation/vendor").rglob("*") if source.is_file() and "__pycache__" not in source.parts)
    for case in plan()["trials"]:files.extend(ROOT/name for name in case["asset_sha256"])
    document={"frozen_at_utc":now(),"plan_sha256":digest(STUDY/"plan.json"),"source_sha256":{str(source.relative_to(ROOT)):digest(source) for source in sorted(set(files))},"protected_sensor_sha256":status["code_sha256"],"policy":"No formal retries; failures and unknowns stay in the denominator. This lock fixes code, not a universal identity claim."}
    target.write_text(json.dumps(document,indent=2)+"\n");print(json.dumps({"frozen":True,"files":len(document["source_sha256"])}))


if __name__=="__main__":main()
