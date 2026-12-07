"""Prospective attempt ledger and code lock shared by the v6 controllers."""

from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parent.parent
STUDY_NAME=os.environ.get("IDENTITY_STUDY","mission-v7")
if not re.fullmatch(r"mission-v[6-9][0-9]*",STUDY_NAME):raise ValueError("Invalid identity study")
STUDY=ROOT/"runs"/STUDY_NAME


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def now():return datetime.now(timezone.utc).isoformat()


def plan():
    p=STUDY/"plan.json"
    if digest(p)!=(STUDY/"plan.sha256").read_text().split()[0]:raise ValueError("Prospective plan changed")
    return json.loads(p.read_text())


def case_for(run_id):
    if not re.fullmatch(r"(pilot|formal)-\d{3}",run_id):raise ValueError("Invalid registered run ID")
    slots=json.loads((STUDY/"registered-attempts.json").read_text())
    if slots["plan_sha256"]!=digest(STUDY/"plan.json"):raise ValueError("Registered scope no longer matches plan")
    slot=next(x for x in slots["attempts"] if x["run_id"]==run_id)
    case=next(x for x in plan()["trials"] if x["trial_id"]==slot["trial_id"])
    return slot,case


def check_formal_lock(run_id):
    if not run_id.startswith("formal-"):return
    p=STUDY/"formal-code-lock.json"
    if not p.exists():raise ValueError("Formal evaluation is not frozen yet")
    data=json.loads(p.read_text())
    if data["plan_sha256"]!=digest(STUDY/"plan.json"):raise ValueError("Formal plan lock mismatch")
    for name,expected in data["source_sha256"].items():
        if digest(ROOT/name)!=expected:raise ValueError("Code changed after formal freeze: "+name)


def append_event(run_id,event,**fields):
    case_for(run_id)
    lock=ROOT/".run"/(STUDY_NAME+"-identity-ledger.lock");lock.parent.mkdir(exist_ok=True)
    with lock.open("a+") as guard:
        fcntl.flock(guard,fcntl.LOCK_EX)
        path=STUDY/"attempt-log.jsonl"
        entries=[json.loads(s) for s in path.read_text().splitlines()] if path.exists() else []
        if event=="started" and any(x["run_id"]==run_id and x["event"]=="started" for x in entries):raise ValueError("This registered attempt already started; no retry is allowed")
        with path.open("a") as output:
            output.write(json.dumps({"at_utc":now(),"run_id":run_id,"event":event,**fields})+"\n");output.flush()


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument("action",choices=("start","close"));parser.add_argument("run_id");parser.add_argument("--status");args=parser.parse_args()
    if args.action=="start":
        check_formal_lock(args.run_id);slot,case=case_for(args.run_id);append_event(args.run_id,"started",trial_id=case["trial_id"],actor=case["actor"],phase=slot["phase"])
    else:append_event(args.run_id,"closed",status=args.status)
    print(json.dumps({"run_id":args.run_id,"recorded":args.action}))
