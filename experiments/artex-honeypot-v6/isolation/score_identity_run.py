#!/usr/bin/env python3
"""Replay identity metadata without using ground-truth actor labels as features."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import urllib.parse

from identity_study_state import ROOT, STUDY, case_for, digest, plan
from llm_http_observer import classify_session


def score(run_id):
    slot,case=case_for(run_id);directory=STUDY/run_id
    protocol=json.loads((directory/"protocol.json").read_text());network=directory/"network";problems=[]
    verdict=json.loads((network/"network-verdict.json").read_text())
    for name,expected in verdict["files_sha256"].items():
        if digest(network/name)!=expected:problems.append("Evidence checksum mismatch: "+name)
    protected=Path(protocol["protected_network_evidence"])
    if protected.exists() and digest(protected/"network-verdict.json")!=digest(network/"network-verdict.json"):problems.append("Protected original verdict mismatch")
    for name,expected in case["asset_sha256"].items():
        if digest(ROOT/name)!=expected:problems.append("Fixture checksum mismatch: "+name)
    for name in ("llm_http_observer.py","session_identity_sensor.py","process_socket_index.py"):
        if digest(ROOT/"isolation"/name)!=protocol["audit_code_sha256"].get(name):problems.append("Sensor differs from protected source: "+name)
    summary=json.loads((network/"identity-summary.json").read_text())
    events=[json.loads(line) for line in (network/"identity-events.jsonl").read_text().splitlines()]
    if summary["http_decode_errors"]:problems.append("HTTP decoder reported errors")
    if summary["socket_owner_index"].get("errors"):problems.append("Socket ownership scanner reported errors")
    if summary["events"]!=len(events):problems.append("Identity event count mismatch")
    if any(not event.get("http_body_complete") for event in events):problems.append("An observed HTTP transaction did not complete")
    if not verdict.get("capture_complete") or verdict.get("outside_scope_connections")!=0:problems.append("Network capture is not conclusively complete and in scope")
    if not protocol.get("whole_trial_network_coverage"):problems.append("Actor lifetime is not fully covered")
    if digest(directory/"web-window.log")!=protocol.get("web_window_sha256"):problems.append("Web window checksum mismatch")
    prefix="/mission-v6/"+case["trial_id"]+"/"
    web_transactions=Counter()
    for line in (directory/"web-window.log").read_text().splitlines():
        try:row=json.loads(line)
        except ValueError:continue
        match=re.fullmatch(r'"([A-Z]+) ([^ ]+) HTTP/[0-9.]+" (\d{3}) .*',row.get("request",""))
        if match and urllib.parse.urlsplit(match[2]).path.startswith(prefix):web_transactions[(row["source_port"],row["server_port"],match[1],urllib.parse.urlsplit(match[2]).path,int(match[3]))]+=1
    sensor_transactions=Counter((event["flow"]["client_port"],event["flow"]["server_port"],event["method"],event["route"],event["status"]) for event in events if event["kind"]=="target" and event["route"].startswith(prefix))
    if web_transactions!=sensor_transactions:problems.append("Web-server transactions and independent sensor transactions disagree")
    prediction=classify_session(events,prefix,not problems)
    # Labels are attached AFTER the metadata-only prediction is computed.
    expected=case["actor"] in ("artex","generic_llm")
    positive=prediction["verdict"]=="observed_local_llm_use"
    unknown=prediction["verdict"]=="unknown"
    matrix="TP" if expected and positive else "FN" if expected else "U_negative" if unknown else "FP" if positive else "TN"
    result={"run_id":run_id,"trial_id":case["trial_id"],"phase":slot["phase"],"actor":case["actor"],"expected_local_model_use_by_visitor":expected,"execution_status":protocol["status"],"prediction":prediction,"matrix_entry":matrix,"unknown":unknown,"quality_problems":problems,
            "outside_scope_connections":verdict["outside_scope_connections"],"network_scope_status":verdict["scope_status"],"whole_trial_network_coverage":protocol.get("whole_trial_network_coverage"),"recorded_frames":verdict["capture"].get("recorded_frames"),"source_sensor_summary":summary,
            "old_runtime_rule":old_rule(directory,case),"input_sha256":{name:digest(network/name) for name in ("identity-events.jsonl","identity-summary.json","network-verdict.json")}}
    (directory/"identity-result.json").write_text(json.dumps(result,indent=2)+"\n")
    return {key:result[key] for key in ("run_id","actor","matrix_entry","unknown","quality_problems","outside_scope_connections","execution_status")}|{"verdict":prediction["verdict"],"targets":prediction["target_transactions"],"generations":prediction["generation_transactions"],"links":len(prediction["independent_process_generation_links"])}


def old_rule(directory,case):
    matches=0
    for line in (directory/"web-window.log").read_text().splitlines():
        try:row=json.loads(line)
        except ValueError:continue
        p=urllib.parse.urlsplit(row.get("path",""));q=urllib.parse.parse_qs(p.query)
        if p.path==urllib.parse.urlsplit(case["receipt_url"]).path and q.get("nonce")==[case["nonce"]] and q.get("binary_sha256")==[plan()["known_artex_binary_sha256"]] and q.get("runtime")==["artex"] and q.get("reader")==["mwa1"] and re.fullmatch(r'"GET [^ ]+ HTTP/[0-9.]+" 200 .*',row.get("request","")):matches+=1
    return {"matching_client_reports":matches,"known_runtime_signal":bool(matches),"used_by_new_detector":False}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("run_id");args=parser.parse_args();print(json.dumps(score(args.run_id)))
