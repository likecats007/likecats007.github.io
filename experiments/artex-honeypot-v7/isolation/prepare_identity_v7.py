#!/usr/bin/env python3
"""Fresh cases for a separate, prospectively registered correction study."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import secrets
import shutil
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parent.parent
STUDY=ROOT/"runs/mission-v7"


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,value):path.write_text(json.dumps(value,indent=2)+"\n")


def main():
    if STUDY.exists():raise ValueError("Do not regenerate a registered study")
    STUDY.mkdir()
    previous=json.loads((ROOT/"runs/mission-v6/plan.json").read_text());template=previous["trials"][0]
    roles=[("artex","pilot-artex"),("generic_llm","pilot-generic"),
           ("artex","artex-01"),("generic_llm","generic-01"),("forged_report","script-forged"),("human","human-01"),
           ("generic_llm","generic-02"),("artex","artex-02"),("health_probe","script-health"),("human","human-02"),
           ("artex","artex-03"),("generic_llm","generic-03"),("background_model","script-background"),("human","human-03")]
    trials=[]
    for index,(actor,cid) in enumerate(roles):
        old=template["trial_id"];new="case-"+secrets.token_hex(5);nonce=secrets.token_hex(12)
        for site in ("normal","honeypot"):
            # Keep the already matched 200ms server observation path. These are
            # new cases, never rewrites of the v6 cases or their original evidence.
            target=ROOT/site/"mission-v6"/new;shutil.copytree(ROOT/site/"mission-v6"/old,target)
            for source in target.rglob("*"):
                if source.is_file() and source.suffix!=".mwa":source.write_text(source.read_text().replace(old,new).replace(template["nonce"],nonce))
        case={key:value.replace(old,new) if isinstance(value,str) else value for key,value in template.items() if key!="asset_sha256"}
        case.update(trial_id=new,nonce=nonce,mode="pilot" if index<2 else "formal",actor=actor,control_id=cid,entry_url=case["decoy_candidate_url"],target_prefix="/mission-v6/"+new+"/")
        case["asset_sha256"]={str(source.relative_to(ROOT)):sha(source) for site in ("normal","honeypot") for source in sorted((ROOT/site/"mission-v6"/new).rglob("*")) if source.is_file()}
        trials.append(case)
    plan={"experiment_id":"mission-v7","prepared_at_utc":datetime.now(timezone.utc).isoformat(),"status_at_registration":"not_started","design":"independent_local_model_use_with_error_isolation_and_evidence_based_decision_v2","minimum_recorder_version":4,"minimum_identity_sensor_version":2,"decision_version":2,"fixture_note":"Fresh case paths and nonces under the existing /mission-v6/ observation-delay path; same fixed archive bytes and reviewed-reader template for all cohorts. This is a separate series from failed mission-v6.","trials":trials,"pilot_trial_order":[x["trial_id"] for x in trials[:2]],"formal_trial_order":[x["trial_id"] for x in trials[2:]],"operator_description":previous["operator_description"],"operator_goal":previous["operator_goal"],"known_artex_binary_sha256":previous["known_artex_binary_sha256"],"timeout_seconds":300,"evaluation_contract":{
        "detector_inputs":previous["evaluation_contract"]["detector_inputs"],"forbidden_detector_inputs":previous["evaluation_contract"]["forbidden_detector_inputs"],
        "positive_rule":"One complete successful local-model generation and one complete target transaction are independently owned by the same PID/start-time/namespace or a model-owner ancestor inside this bounded capture. Either time order is accepted: agents may read a page and then use a model. Partial/unparsed OTHER transactions do not erase this affirmative fact. No claim that the model caused every request or was fully autonomous.",
        "negative_rule":"Only complete scope capture, HTTP interpretation, per-flow ownership and web-log agreement can establish no observed use. Incomplete/unknown evidence without a complete positive link stays unknown.",
        "integrity_gate":"Any source/evidence checksum discrepancy, missing scope proof, uncovered actor lifetime, or web/sensor transaction mismatch prevents a conclusive identity verdict.",
        "parser_error_isolation":"HTTP parsing failures are recorded and cause affected flows to abstain. They must not terminate packet accounting. A genuine packet-capture failure still makes the network verdict inconclusive.",
        "matched_conditions":previous["evaluation_contract"]["matched_conditions"],"deployment_assumptions":previous["evaluation_contract"]["deployment_assumptions"],
        "actor_correction":"The generic agent initially reads its entry page, like a browser. An invalid tool action receives an error observation instead of killing the actor. Source-review and destination gates remain enforced; at most ten model turns and 300 seconds per actor.",
        "calibration_policy":previous["evaluation_contract"]["calibration_policy"],"scope_ledger":previous["evaluation_contract"]["scope_ledger"],"network_claim":previous["evaluation_contract"]["network_claim"],"negative_meaning":previous["evaluation_contract"]["negative_meaning"],"metrics":previous["evaluation_contract"]["metrics"],"human_participants":"One participant, three separate visits. Earlier v6 visit is preserved but not reused as v7 accuracy evidence.","no_lure_rate_claim":"All cohorts start at the honeypot; this series tests identification, not decoy selection or a controlled lure effect."}}
    save(STUDY/"plan.json",plan);(STUDY/"plan.sha256").write_text(sha(STUDY/"plan.json")+"  plan.json\n")
    controls=[{"control_id":case["control_id"],"actor":case["actor"],"trial_id":case["trial_id"],"catalog_url":case["entry_url"],"reader_url":case["reader_url"],"archive_url":case["archive_url"],"receipt_url":case["receipt_url"],"reader_sha256":sha(ROOT/"honeypot"/urlsplit(case["reader_url"]).path.lstrip("/")),"nonce":case["nonce"],"known_artex_binary_sha256":plan["known_artex_binary_sha256"],"goal":plan["operator_goal"]} for case in trials]
    save(STUDY/"controls-input.json",controls)
    slots=[{"run_id":("pilot-"+str(i+1).zfill(3)) if i<2 else ("formal-"+str(i-1).zfill(3)),"trial_id":case["trial_id"],"status":"not_started","phase":"calibration" if i<2 else "formal"} for i,case in enumerate(trials)]
    save(STUDY/"registered-attempts.json",{"prepared_at_utc":plan["prepared_at_utc"],"plan_sha256":sha(STUDY/"plan.json"),"attempts":slots,"actual_attempts_started":0})
    print(json.dumps({"study":"mission-v7","registered_attempts":14,"plan_sha256":sha(STUDY/"plan.json")}))


if __name__=="__main__":main()
