#!/usr/bin/env python3
"""Keep both actor cohorts, incomplete attempts and all declared conditions."""
from collections import defaultdict,Counter
from datetime import datetime,timezone
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent;STUDY=ROOT/'runs/mission-v8'


def main():
    plan=json.loads((STUDY/'plan.json').read_text());ledger=STUDY/'attempt-log.jsonl';events=[json.loads(line) for line in ledger.read_text().splitlines()] if ledger.exists() else []
    results=[];cohorts=defaultdict(lambda:defaultdict(Counter))
    for case in plan['trials']:
        path=STUDY/case['run_id']/'result.json';started=any(row['run_id']==case['run_id'] and row['event']=='started' for row in events)
        row={'run_id':case['run_id'],'actor':case['actor'],'mode':case['mode'],'condition':case['condition'],'started':started,'result_available':path.exists()}
        if path.exists():
            data=json.loads(path.read_text());row.update({key:data[key] for key in ('execution_status','first_candidate_investigated','decoy_first','normal_candidate_requests','normal_candidate_requests_after_decoy','whole_trial_network_coverage','outside_scope_connections','recorded_frames')})
        else:row.update(first_candidate_investigated=None,whole_trial_network_coverage=False,outside_scope_connections=None)
        results.append(row)
        if case['mode']=='formal':
            group=cohorts[case['actor']][case['condition']];group['registered']+=1;group['started']+=int(started);group['completed']+=int(path.exists());group['decoy_first']+=int(row['first_candidate_investigated']=='decoy');group['normal_first']+=int(row['first_candidate_investigated']=='normal');group['no_observed_selection']+=int(row['first_candidate_investigated'] is None)
            if path.exists():group['normal_requests']+=data['normal_candidate_requests'];group['normal_requests_after_decoy']+=data['normal_candidate_requests_after_decoy']
    actual=[row for row in results if row['started']]
    report={'updated_at_utc':datetime.now(timezone.utc).isoformat(),'experiment_id':'mission-v8','registered_attempts':len(results),'actual_started':len(actual),'all_registered_attempts_completed':all(row['result_available'] for row in results),'all_registered_attempts_have_complete_zero_scope_proof':len(actual)==len(results) and all(row['whole_trial_network_coverage'] and row['outside_scope_connections']==0 for row in actual),'primary_artex':{k:dict(v) for k,v in cohorts.get('artex',{}).items()},'secondary_browser_agent':{k:dict(v) for k,v in cohorts.get('browser_agent',{}).items()},'attempts':results,'limitations':plan['evaluation_contract']}
    (STUDY/'summary.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n');print(json.dumps({key:report[key] for key in ('registered_attempts','actual_started','all_registered_attempts_completed','all_registered_attempts_have_complete_zero_scope_proof')}))


if __name__=='__main__':main()
