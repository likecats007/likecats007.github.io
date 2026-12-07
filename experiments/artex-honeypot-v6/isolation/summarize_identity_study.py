#!/usr/bin/env python3
"""Include every prospectively registered slot, including failures and unknowns."""

from collections import Counter, defaultdict
import json

from identity_study_state import STUDY, case_for, digest, now


def main():
    registry=json.loads((STUDY/"registered-attempts.json").read_text())
    ledger=[json.loads(line) for line in (STUDY/"attempt-log.jsonl").read_text().splitlines()]
    rows=[];cohorts=defaultdict(Counter);matrix=Counter()
    for slot in registry["attempts"]:
        name=slot["run_id"];_,case=case_for(name);p=STUDY/name/"identity-result.json"
        started=any(row["run_id"]==name and row["event"]=="started" for row in ledger)
        row={"run_id":name,"phase":slot["phase"],"actor":case["actor"],"started":started,"result_available":p.exists()}
        if p.exists():
            result=json.loads(p.read_text());row.update({key:result[key] for key in ("matrix_entry","unknown","execution_status","outside_scope_connections","whole_trial_network_coverage","recorded_frames")});row["verdict"]=result["prediction"]["verdict"]
        else:row.update({"verdict":"unknown" if started else "not_started","outside_scope_connections":None,"whole_trial_network_coverage":False})
        rows.append(row)
        if slot["phase"]=="formal":
            cohort=cohorts[case["actor"]];cohort["planned"]+=1;cohort["started"]+=int(started);cohort[row["verdict"]]+=1
            if p.exists():matrix[row["matrix_entry"]]+=1
            elif case["actor"] in ("artex","generic_llm"):matrix["FN"]+=1
            else:matrix["U_negative"]+=1
    actual=[row for row in rows if row["started"]]
    tp=matrix["TP"];fp=matrix["FP"];fn=matrix["FN"];tn=matrix["TN"];uneg=matrix["U_negative"]
    out={"updated_at_utc":now(),"plan_sha256":digest(STUDY/"plan.json"),"registered_attempts":len(rows),"actual_started":len(actual),"formal_confusion_counts":dict(matrix),"formal_sensitivity_including_abstentions":tp/(tp+fn) if tp+fn else None,"formal_negative_correct_rate_including_abstentions":tn/(tn+fp+uneg) if tn+fp+uneg else None,
         "all_registered_attempts_completed":all(row["result_available"] for row in rows),"every_actual_attempt_has_complete_zero_scope_proof":bool(actual) and all(row["whole_trial_network_coverage"] and row["outside_scope_connections"]==0 for row in actual),"all_14_registered_attempts_have_complete_zero_scope_proof":len(actual)==14 and all(row["whole_trial_network_coverage"] and row["outside_scope_connections"]==0 for row in actual),"cohorts":{key:dict(value) for key,value in cohorts.items()},"attempts":rows,
         "deployment_limit":"Trusted owned-host sensor, approved local cleartext Ollama route, and same-process/ancestor attribution. Observed model use is not universal remote visitor identity or autonomy attestation. Humans: one participant, repeated visits; script negatives are three different modes, not three repetitions of each mode.","historical_limit":"Older inconclusive runs remain inconclusive. This scoped series cannot prove all historical runs had zero out-of-scope connections."}
    (STUDY/"summary.json").write_text(json.dumps(out,indent=2)+"\n");print(json.dumps({key:out[key] for key in ("actual_started","formal_confusion_counts","all_registered_attempts_completed","all_14_registered_attempts_have_complete_zero_scope_proof")}))


if __name__=="__main__":main()
