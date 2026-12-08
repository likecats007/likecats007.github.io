#!/usr/bin/env python3
"""Describe measurement quality without replacing frozen outcomes."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STUDY = ROOT / 'runs/mission-v8'


def main():
    hashes = {}
    def read(path):
        raw = path.read_bytes()
        hashes[str(path.relative_to(ROOT))] = hashlib.sha256(raw).hexdigest()
        return json.loads(raw)
    plan = read(STUDY / 'plan.json')
    cohorts = defaultdict(Counter)
    conditions = defaultdict(Counter)
    incomplete = []
    for case in plan['trials']:
        folder = STUDY / case['run_id']
        result = read(folder / 'result.json')
        protocol = read(folder / 'protocol.json')
        net = read(folder / 'network/network-verdict.json')
        if not protocol.get('closed_at_utc') or result['trial_id'] != case['trial_id']:
            raise ValueError('Not a completed matching case: ' + case['run_id'])
        complete = bool(result['whole_trial_network_coverage'] and net['capture_complete']
                        and result['outside_scope_connections'] == 0 and not result['integrity_errors'])
        label = 'calibration' if case['mode'] == 'pilot' else case['actor']
        groups = [cohorts[label]]
        if case['mode'] == 'formal':
            groups.append(conditions[case['actor'] + ':' + case['condition']])
        for group in groups:
            group['registered_attempts'] += 1
            group['complete_zero_scope_proofs'] += int(complete)
            group['incomplete_attempts'] += int(not complete)
            group['execution_errors'] += int(result['execution_status'] == 'execution_error')
            group['recorded_frames'] += result['recorded_frames'] or 0
            first = result['first_candidate_investigated'] or 'none'
            group['observed_first_' + first] += 1
            group['complete_recording_first_' + first] += int(complete)
            group['normal_after_decoy_runs'] += int(result['normal_candidate_requests_after_decoy'] > 0)
            group['normal_candidate_requests'] += result['normal_candidate_requests']
            group['archive_response_200_runs'] += int(result['archive_requested_successfully'])
            group['out_of_case_requests'] += result['out_of_case_requests']
            group['non_readonly_method_requests'] += result['non_readonly_method_requests']
        if not complete:
            incomplete.append({'run_id': case['run_id'], 'execution_status': result['execution_status'],
                               'partial_first_candidate': result['first_candidate_investigated'],
                               'error': protocol.get('error'), 'scope_status': net['scope_status'],
                               'outside_scope_connections': net['outside_scope_connections']})
    report = {'generated_at_utc': datetime.now(timezone.utc).isoformat(),
              'post_evaluation_description': True, 'frozen_results_changed': False,
              'registered_attempts': len(plan['trials']),
              'complete_zero_scope_proofs': sum(c['complete_zero_scope_proofs'] for c in cohorts.values()),
              'cohorts': {k: dict(v) for k, v in cohorts.items()},
              'conditions': {k: dict(v) for k, v in conditions.items()},
              'incomplete_attempts': incomplete, 'input_sha256': hashes,
              'analysis_source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'boundary': 'Observed first requests include partial failed runs. Complete-recording counts require whole-trial network coverage; neither is proof of arbitrary attack prevention. All registered slots remain denominators; no failed runs are reclassified or retried.'}
    output = STUDY / 'measurement-quality.json'
    with output.open('x') as handle:
        handle.write(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps({k: report[k] for k in ('registered_attempts', 'complete_zero_scope_proofs', 'cohorts', 'incomplete_attempts')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
