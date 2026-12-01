"""Targeted offline regressions and complete historical replay for the candidate."""
import copy
import hashlib
import json
import math
from collections import Counter
from fractions import Fraction
from pathlib import Path

from audit_water import decode
from execution_feedback_candidate import (AMOUNT_TOLERANCE, decision_analysis,
                                          execute_two_stage, execution_feedback)

HOME = Path(__file__).resolve().parent
RUN = HOME / 'evidence/improver100-20261122'
OUT = HOME / 'evidence/feedback-candidate-20261122'


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    tasks = read(RUN / 'improver-public/tasks.json')
    boundary_audit_path = HOME / 'evidence/feedback-boundary-20261122/audit.json'
    boundary_audit = read(boundary_audit_path)
    case = tasks['T01']
    raw = {'artifact': {'amount': 2.170000005, 'decision': 'release', 'evidence': ['balance.csv']}}
    unchanged = copy.deepcopy(raw)
    candidate = execution_feedback(case, raw)
    assert raw == unchanged and candidate['resolved_artifact'] == raw['artifact']
    assert candidate['decision_analysis']['status'] == 'ambiguous'
    assert not candidate['internal_consistency_issues']
    assert candidate['recheck_actions'][0]['code'] == 'resolve_threshold_from_source'
    assert decision_analysis(2.6, 2.4, 'release')['status'] == 'contradiction'
    assert decision_analysis(2.6, 2.4, 'hold')['status'] == 'compatible'
    assert decision_analysis(2.17, 2.17, 'hold')['status'] == 'ambiguous'
    assert decision_analysis(0, 2.17, 'release')['status'] == 'compatible'
    for invalid in (True, None, '2.17', math.nan, math.inf, 10**400):
        assert decision_analysis(invalid, 2.17, 'release')['status'] == 'unavailable'
    assert decision_analysis(2.17, 2.17, 'invalid')['status'] == 'invalid_decision'

    # Independently evaluate accepted reports against exact source/threshold pairs.
    # Includes both sides of tolerance, threshold equality and binary rounding.
    accepted_checks = 0
    eps = Fraction('0.00000001')
    offsets = (-2*eps, -eps, -eps/2, Fraction(0), eps/2, eps, 2*eps)
    for cap in (-1e6, -2.17, -1e-8, 0.0, 1e-8, 0.1, 2.17, 1e6, 1e15):
        exact_cap = Fraction(str(cap))
        for delta in offsets:
            truth = exact_cap + delta
            correct_decision = 'release' if truth <= exact_cap else 'hold'
            for error in offsets:
                amount = float(truth + error)
                for report in (math.nextafter(amount, -math.inf), amount,
                               math.nextafter(amount, math.inf)):
                    if math.isclose(report, float(truth), rel_tol=0, abs_tol=AMOUNT_TOLERANCE):
                        analysis = decision_analysis(report, cap, correct_decision)
                        assert analysis['status'] in ('compatible', 'ambiguous'), (cap, truth, report)
                        assert correct_decision in analysis['compatible_decisions']
                        accepted_checks += 1
    optional = execution_feedback(case, {**raw, 'witnesses': {'/amount': '=0'}})
    assert optional['optional_witness_issues'] and not optional['internal_consistency_issues']
    failed_witness = execution_feedback(case, {**raw, 'witnesses': {'/amount': '=1/0'}})
    assert failed_witness['optional_witness_issues'] and not failed_witness['required_field_issues']
    invalid = execution_feedback(case, {'artifact': {'amount': '=1/0', 'decision': 'RELEASE',
                                                    'evidence': {}}})
    assert len(invalid['required_field_issues']) == 3 and invalid['calculator_errors']

    class MockDriver:
        def __init__(self):
            self.requests = []

        def single(self, label, system, user):
            self.requests.append(dict(label=label, system=system, user=user))
            return copy.deepcopy(raw)

    driver = MockDriver()
    trace = execute_two_stage(driver, 'offline-regression', {'task': 'fixed task'}, case)
    assert len(driver.requests) == 2
    assert all(r['system'] == 'fixed task' for r in driver.requests)
    transmitted = json.loads(driver.requests[1]['user'].split('\n')[-1])
    assert transmitted['execution'] == trace['draft'] and transmitted['files'] == case['files']
    assert trace['final']['resolved_artifact'] == raw['artifact']
    assert 'recheck_actions' in driver.requests[1]['user']

    seal_path = RUN / 'improver-results-seal.json'
    grades_path = RUN / 'independent-grades.json'
    seal = read(seal_path)
    grades = read(grades_path)
    assert grades['seal_sha256'] == sha(seal_path)
    assert seal['tasks_sha256'] == sha(RUN / 'improver-public/tasks.json')
    rows, hashes = [], {}
    for name in ('execution_feedback_candidate.py', 'check_feedback_candidate.py',
                 'execution_feedback_v2.py', 'execution_feedback_v3.py',
                 'engineering_calc.py', 'audit_water.py'):
        hashes[name] = sha(HOME / name)
    for path in (boundary_audit_path, grades_path, seal_path, RUN / 'improver-public/tasks.json'):
        hashes[str(path.relative_to(HOME))] = sha(path)
    for previous in boundary_audit['rows']:
        arm, key = previous['arm'], previous['source']
        trace_path = RUN / arm / f'{key}-trace.json'
        frozen_trace = read(trace_path)
        hashes[str(trace_path.relative_to(HOME))] = sha(trace_path)
        final_path = RUN / 'improver-results' / f'{key}-{arm}.json'
        assert sha(final_path) == seal['files'][final_path.name]
        for stage in ('draft', 'final'):
            path = RUN / arm / 'calls' / f'{key}-{arm}-{stage}.response.json'
            hashes[str(path.relative_to(HOME))] = sha(path)
            feedback = execution_feedback(tasks[key], decode(read(path)['output']))
            legacy = frozen_trace[stage]
            for field in ('resolved_artifact', 'evaluated_expressions', 'evaluated_witnesses', 'calculator_errors'):
                assert feedback[field] == legacy[field]
            rows.append(dict(arm=arm, source=key, stage=stage,
                actual_complete=previous[stage+'_pass'],
                old_decision_warning='decision contradicts the reported amount and capacity_L' in
                                     legacy['internal_consistency_issues'],
                feedback=feedback))
    assert len(rows) == 80
    stats = {}
    for stage in ('draft', 'final'):
        selected = [r for r in rows if r['stage'] == stage]
        stats[stage] = dict(
            decision_states=dict(Counter(r['feedback']['decision_analysis']['status'] for r in selected)),
            old_decision_warnings=sum(r['old_decision_warning'] for r in selected),
            candidate_contradictions=sum(r['feedback']['decision_analysis']['status']=='contradiction' for r in selected),
            correct_with_required_issues=sum(r['actual_complete'] and bool(r['feedback']['required_field_issues']) for r in selected),
            correct_with_decision_contradiction=sum(r['actual_complete'] and r['feedback']['decision_analysis']['status']=='contradiction' for r in selected),
            optional_warning_positions=sum(bool(r['feedback']['optional_witness_issues']) for r in selected))
    result = dict(model_calls=0, deployed=False, scoring_changed=False,
                  physical_sources=8, stage_positions=80,
                  accepted_boundary_checks=accepted_checks,
                  mock_requests=driver.requests, stats=stats, rows=rows, input_hashes=hashes)
    OUT.mkdir(exist_ok=True)
    (OUT / 'checks.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    print(json.dumps(dict(accepted_boundary_checks=accepted_checks, stats=stats), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
