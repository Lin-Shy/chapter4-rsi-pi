"""Offline, post-hoc draft/final audit; never changes policies or frozen grades."""
import ast
import csv
import hashlib
import io
import json
import math
from collections import Counter
from fractions import Fraction
from pathlib import Path

from audit_water import decode
from execution_feedback_v3 import execution_feedback

HOME = Path(__file__).resolve().parent
RUN = HOME / 'evidence/improver100-20261122'
OUT = HOME / 'evidence/feedback-boundary-20261122'
ARMS = ('parent', 'early1', 'later1', 'early2', 'later2')


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    oracle_path = HOME / 'benchmarks/improver_20261122/custodian/oracle.py'
    ready = read(oracle_path.parent.parent / 'READY.json')
    assert sha(oracle_path) == ready['oracle_sha256']
    # Load only the unchanged pure scoring functions from the hash-verified source.
    # This avoids its Windows credential dependency and never opens the vault.
    tree = ast.parse(oracle_path.read_text(encoding='utf8'))
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                 and node.name in ('points', 'reference', 'assess')]
    assert len(functions) == 3
    namespace = dict(csv=csv, io=io, math=math, Fraction=Fraction)
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(oracle_path), 'exec'), namespace)
    assess = namespace['assess']
    tasks_path = RUN / 'improver-public/tasks.json'
    tasks = read(tasks_path)
    grades = read(RUN / 'independent-grades.json')
    seal = read(RUN / 'improver-results-seal.json')
    assert grades['seal_sha256'] == sha(RUN / 'improver-results-seal.json')
    assert grades['lock_sha256'] == sha(RUN / 'versions.json')
    assert seal['tasks_sha256'] == sha(tasks_path)
    inputs = {str(oracle_path.relative_to(HOME)): sha(oracle_path)}
    for name in ('execution_feedback_v3.py', 'execution_feedback_v2.py', 'engineering_calc.py'):
        assert sha(HOME / name) == read(RUN / 'plan.json')['hashes'][name]
        inputs[name] = sha(HOME / name)
    for path in (tasks_path, RUN / 'independent-grades.json', RUN / 'versions.json',
                 RUN / 'improver-results-seal.json', RUN / 'plan.json',
                 oracle_path.parent.parent / 'READY.json', HOME / 'audit_water.py', Path(__file__)):
        inputs[str(path.relative_to(HOME))] = sha(path)
    rows = []
    for arm in ARMS:
        for key, case in sorted(tasks.items()):
            trace_path = RUN / arm / f'{key}-trace.json'
            trace = read(trace_path)
            inputs[str(trace_path.relative_to(HOME))] = sha(trace_path)
            stage_fields = {}
            for stage in ('draft', 'final'):
                prefix = RUN / arm / 'calls' / f'{key}-{arm}-{stage}'
                request_path = Path(str(prefix) + '.request.json')
                response_path = Path(str(prefix) + '.response.json')
                request, response = read(request_path), read(response_path)
                for path in (request_path, response_path):
                    inputs[str(path.relative_to(HOME))] = sha(path)
                assert response['httpStatus'] == 200 and response['stop'] != 'error'
                assert response['sent']['messages'] == [
                    {'role': 'system', 'content': request['system']},
                    {'role': 'user', 'content': request['user']}]
                replay = execution_feedback(case, decode(response['output']))
                assert replay == trace[stage]
                stage_fields[stage] = assess(case, replay['resolved_artifact'])
                if stage == 'final':
                    transmitted = json.loads(request['user'].split('\n')[-1])
                    assert transmitted['execution'] == trace['draft']
                    assert transmitted['files'] == case['files']
            final_path = RUN / 'improver-results' / f'{key}-{arm}.json'
            assert sha(final_path) == seal['files'][final_path.name]
            assert read(final_path) == trace['final']['resolved_artifact']
            assert stage_fields['final'] == grades['groups'][arm]['task_fields'][key]
            draft_pass = all(stage_fields['draft'].values())
            final_pass = all(stage_fields['final'].values())
            warned = bool(trace['draft']['internal_consistency_issues'] or
                          trace['draft']['calculator_errors'])
            final_warned = bool(trace['final']['internal_consistency_issues'] or
                                trace['final']['calculator_errors'])
            # Separate researcher counterfactual; never overwrite the delivery.
            artifact = trace['final']['resolved_artifact']
            projected = dict(artifact) if isinstance(artifact, dict) else artifact
            if (isinstance(projected, dict) and
                    type(projected.get('amount')) in (int, float) and
                    math.isfinite(projected['amount'])):
                projected['decision'] = ('release' if projected['amount'] <=
                                         case['settings']['capacity_L'] else 'hold')
            projected_fields = assess(case, projected)
            rows.append(dict(arm=arm, source=key, family=grades['families'][key],
                draft_pass=draft_pass, final_pass=final_pass,
                draft_warned=warned, final_warned=final_warned,
                transition=('pass' if draft_pass else 'fail') + '_to_' +
                           ('pass' if final_pass else 'fail'),
                draft_wrong_fields=[k for k,v in stage_fields['draft'].items() if not v],
                final_wrong_fields=[k for k,v in stage_fields['final'].items() if not v],
                projected_artifact=projected,
                projection_changed=projected != artifact,
                projected_pass=all(projected_fields.values()),
                draft_issues=trace['draft']['internal_consistency_issues'],
                final_issues=trace['final']['internal_consistency_issues'],
                draft_calculator_errors=trace['draft']['calculator_errors'],
                final_calculator_errors=trace['final']['calculator_errors']))
    assert len(rows) == 40
    groups = {}
    for arm in ARMS:
        selected = [r for r in rows if r['arm'] == arm]
        groups[arm] = dict(transitions=dict(Counter(r['transition'] for r in selected)),
            draft_passes=sum(r['draft_pass'] for r in selected),
            final_passes=sum(r['final_pass'] for r in selected),
            draft_warned=sum(r['draft_warned'] for r in selected),
            final_warned=sum(r['final_warned'] for r in selected),
            warned_draft_to_pass=sum(r['draft_warned'] and r['final_pass'] for r in selected),
            silent_wrong_drafts=sum(not r['draft_warned'] and not r['draft_pass'] for r in selected),
            silent_wrong_finals=sum(not r['final_warned'] and not r['final_pass'] for r in selected),
            projected_passes=sum(r['projected_pass'] for r in selected),
            projection_gains=sum(r['projected_pass'] and not r['final_pass'] for r in selected),
            projection_losses=sum(r['final_pass'] and not r['projected_pass'] for r in selected))
    # A researcher-built boundary example, never a model response or extra score.
    boundary_case = tasks['T01']
    volume, decision = namespace['reference'](boundary_case)
    assert float(volume) == boundary_case['settings']['capacity_L']
    accepted = dict(amount=float(volume) + 5e-9, decision=decision,
                    evidence=list(boundary_case['files']))
    assert accepted['amount'] > boundary_case['settings']['capacity_L']
    forced = {**accepted, 'decision': 'hold'}
    assert all(assess(boundary_case, accepted).values())
    assert not all(assess(boundary_case, forced).values())
    boundary = dict(kind='researcher constructed tolerance counterexample, not model data',
        source='T01', original_artifact=accepted, projected_artifact=forced,
        original_fields=assess(boundary_case, accepted),
        projected_fields=assess(boundary_case, forced),
        feedback=execution_feedback(boundary_case, {'artifact': accepted}))
    assert boundary['feedback']['internal_consistency_issues'] == [
        'decision contradicts the reported amount and capacity_L']
    result = dict(scope='post-hoc diagnosis, no intervention or deployment',
        model_calls=0, physical_sources=8, paired_executions=40,
        exposure=dict(sources=sorted(tasks), use='post-hoc scoring and method diagnosis',
                      future_status='exposed; do not reuse as unseen evaluation'),
        input_hashes=inputs, groups=groups, rows=rows,
        tolerance_counterexample=boundary)
    OUT.mkdir(exist_ok=True)
    (OUT / 'audit.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    with (OUT / 'stage-transitions.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(groups, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
