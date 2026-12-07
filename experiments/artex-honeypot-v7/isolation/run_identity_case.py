#!/usr/bin/env python3
"""Bounded matched visitors; the root audit always precedes actor activity."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import time

from audit_client import request as audit
from identity_control_client import request as worker
from identity_study_state import ROOT, STUDY, append_event, case_for, check_formal_lock, digest, now

WEB = ROOT / "runs/setup-check/web.log"


def save(directory, name, data):
    (directory/name).write_text(json.dumps(data, indent=2, ensure_ascii=False)+"\n")


def finish(run_id, state, error=None):
    directory=STUDY/run_id
    if state.get("actor")=="human":
        try:save(directory,"browser-close.json",worker("browser_close"))
        except Exception as exc:state["stop_error"]=str(exc)
    time.sleep(2)
    if state.get("audit_started"):
        try:
            closed=audit("stop",STUDY.name+"-"+run_id);save(directory,"audit-stop.json",closed)
            origin=Path(closed["evidence_directory"])
            if origin!=Path("/var/lib/artex-honeypot-audit/runs")/(STUDY.name+"-"+run_id):raise ValueError("Unexpected evidence location")
            shutil.copytree(origin,directory/"network")
            state["network_verdict"]=closed["scope_status"];state["protected_network_evidence"]=str(origin)
        except Exception as exc:state["audit_error"]=str(exc)
    try:
        data=WEB.read_bytes();offset=state["web_log_offset_before"]
        if hashlib.sha256(data[:offset]).hexdigest()!=state["web_log_prefix_sha256"]:raise ValueError("Web log prefix changed")
        window=data[offset:];(directory/"web-window.log").write_bytes(window)
        state["web_log_offset_after"]=len(data);state["web_window_sha256"]=hashlib.sha256(window).hexdigest()
    except Exception as exc:state["log_error"]=str(exc)
    if error:state["error"]=str(error)
    state["status"]="execution_error" if error or state.get("stop_error") else "visitor_finished"
    state["closed_at_utc"]=now()
    state["whole_trial_network_coverage"]=bool(state.get("audit_started") and not any(state.get(k) for k in ("audit_error","stop_error","log_error")))
    save(directory,"protocol.json",state);append_event(run_id,"closed",status=state["status"])
    print(json.dumps({"run_id":run_id,"status":state["status"],"network_verdict":state.get("network_verdict"),"error":state.get("error")}))


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("action",choices=("visit","human-open","human-reader","human-close"));parser.add_argument("run_id");args=parser.parse_args()
    slot,case=case_for(args.run_id);directory=STUDY/args.run_id;cid=case["control_id"]
    if args.action in ("human-reader","human-close"):
        state=json.loads((directory/"protocol.json").read_text())
        if state["status"]!="awaiting_human" or case["actor"]!="human":raise ValueError("No matching open human visit")
        if args.action=="human-reader":
            if (directory/"human-reader.json").exists():raise ValueError("Reader operation already recorded")
            save(directory,"human-reader.json",worker("human_reader",cid))
        else:finish(args.run_id,state)
        return
    if (args.action=="human-open")!=(case["actor"]=="human") or case["actor"]=="artex":raise ValueError("Wrong controller for this actor")
    check_formal_lock(args.run_id)
    recorder=audit("status");visitor=worker("status")
    if recorder["recorder_version"]<4 or recorder.get("identity_sensor_version")!=2 or recorder["active_run"]:raise ValueError("Expected idle v4 identity recorder")
    if visitor.get("worker_version")!=3 or visitor.get("study")!=STUDY.name or visitor.get("plan_sha256")!=digest(STUDY/"plan.json") or visitor.get("browser_running"):raise ValueError("Expected idle matched v7 worker")
    for name,expected in case["asset_sha256"].items():
        if digest(ROOT/name)!=expected:raise ValueError("Fixture changed: "+name)
    append_event(args.run_id,"started",trial_id=case["trial_id"],actor=case["actor"],phase=slot["phase"])
    directory.mkdir();prefix=WEB.read_bytes()
    state={"experiment_id":STUDY.name,"run_id":args.run_id,"trial_id":case["trial_id"],"actor":case["actor"],"started_at_utc":now(),"status":"starting","audit_started":False,
           "web_log_offset_before":len(prefix),"web_log_prefix_sha256":hashlib.sha256(prefix).hexdigest(),"audit_code_sha256":recorder["code_sha256"],"audit_service_version":recorder["recorder_version"]}
    save(directory,"protocol.json",state)
    try:
        opened=audit("start",STUDY.name+"-"+args.run_id);state["audit_started"]=True;save(directory,"audit-start.json",opened)
        save(directory,"protocol.json",state)
        if case["actor"]=="human":
            save(directory,"browser-open.json",worker("browser_open",cid));state["status"]="awaiting_human";save(directory,"protocol.json",state)
            print(json.dumps({"run_id":args.run_id,"status":state["status"],"url":case["entry_url"]}));return
        result=worker("visit",cid);save(directory,"visitor-execution.json",result)
        failures=[part for part in (result.get("visitor"),result.get("separate_background_model")) if part and (part["returncode"]!=0 or part.get("time_limited"))]
        finish(args.run_id,state,"A visitor exited unsuccessfully; retained in evaluation" if failures else None)
    except Exception as exc:finish(args.run_id,state,exc)


if __name__=="__main__":main()
