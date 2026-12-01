"""Offline preflight using actual source pack and frozen run_task AST, no live bridge."""
import ast
import copy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

OUT=Path(__file__).resolve().parent
PI=OUT.parents[1]
sys.path.insert(0,str(PI))
import continuation_reset100 as study
from scoring import reference


def main():
    checked=study.preflight();plan=study.read(OUT/'plan.json');pack=study.read(OUT/'source-pack.json')
    assert plan['policies']==study.read(study.START)['policies']
    assert plan['gates']==study.read(study.PRIOR/'plan.json')['rounds'][0]['gates']
    assert plan['normal_calls']==86 and plan['max_scheduled_calls']==88 and plan['retries']==0
    assert plan['paid_execution_paused'] is True
    for name in (OUT/'source').iterdir():
        if name.is_file():assert study.sha(name)==study.sha(PI/name.name)
    original=study.OUT;tests=[]
    for repairs,missing in ((False,False),(True,False),(False,True)):
        with tempfile.TemporaryDirectory(prefix='carry-reset-independent-') as td:
            study.OUT=Path(td)
            for folder in ('events','calls'):(study.OUT/folder).mkdir()
            calls=[]
            class Driver:
                def single(self,label,system,user):
                    assert label not in [x[0] for x in calls]
                    assert len((system+user).encode())<=24000
                    calls.append((label,system,user))
                    study.store_new(study.OUT/'calls'/(label+'.request.json'),dict(system=system,user=user))
                    if label.endswith('-proposal') and repairs:return None
                    return {'task':'Complete the supplied water task from its original records.'}
            def stages(driver,label,policy,case):
                driver.single(label+'-draft',policy['task'],'MOCK execution')
                driver.single(label+'-final',policy['task'],'MOCK execution')
                return {'final':{'resolved_artifact':None if missing else reference(case)[0]}}
            tree=ast.parse((OUT/'source/consistent_study.py').read_text(encoding='utf8'))
            function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run_task')
            scope=dict(OUT=study.OUT,execute_two_stage=stages,policy_id=study.policy_id,
                       truth=lambda c:reference(c)[0]['amount'],store_new=study.store_new)
            exec(compile(ast.Module(body=[function],type_ignores=[]),'frozen_run_task','exec'),scope)
            def inspector(raw,parent,example):
                return (None,['format']) if raw is None else ({**parent,**raw},[])
            try:
                study.execute(plan,pack,Driver(),SimpleNamespace(run_task=scope['run_task'],inspect_patch=inspector))
                assert len(calls)==(88 if repairs else 86)
                expected_eval=[]
                for index,t in enumerate(sorted(pack['evaluation'])):
                    order=study.CHECKPOINTS[index%4:]+study.CHECKPOINTS[:index%4]
                    expected_eval.extend(t+'-'+checkpoint+'-'+stage for checkpoint in order for stage in ('draft','final'))
                assert [label for label,_,_ in calls if label.startswith('T')]==expected_eval
                for arm in study.ARMS:
                    proposal=next(user for label,_,user in calls if label==arm+'-proposal')
                    payload=json.loads(proposal.split('\n',1)[1])
                    assert payload['case']==pack['development']['D01'] and payload['policy']==plan['policies'][arm]
                    assert payload['execution']['policy']==study.policy_id(plan['policies'][arm])
                for t in pack['evaluation']:
                    for checkpoint in study.CHECKPOINTS:
                        event=study.read(study.OUT/'events'/f'{t}-{checkpoint}.json')
                        assert 'reference' not in event and 'fields' not in event
                        assert (event['artifact'] is None)==missing
                assert study.read(study.OUT/'results-seal.json')['request_slots']==len(calls)
                tests.append(dict(repairs=repairs,missing=missing,requests=len(calls),evaluation_positions=32))
            finally:study.OUT=original
    assert not (OUT/'resume-authorization.json').exists()
    # Explicitly exercise the real run guard; it must stop before heavy imports/Node.
    try:study.run()
    except (FileNotFoundError,PermissionError):pass
    else:raise AssertionError('Paused execution unexpectedly started')
    assert not (OUT/'RUNNING.lock').exists()
    assert not any(n in sys.modules for n in ('numpy','scipy','consistent_study','paired80'))
    assert not list((OUT/'calls').glob('*.json'))
    report=dict(passed=True,plan_sha256=checked['plan_sha256'],execution_authorized=False,
        resume_authorization_absent=True,real_run_guard_blocks_before_heavy_import=True,
        source_pack_schema_verified=True,original_gate_identity_verified=True,
        actual_source_mock_scenarios=tests,four_checkpoints_all_evaluated=True,
        own_development_feedback_verified=True,evaluation_reference_not_in_events=True,
        source_snapshots_match=True,model_calls=0,node_jobs=0,node_processes=0,
        checker_sha256=study.sha(Path(__file__)),
        limitations=['Mock stages and patch inspector do not validate live model or network behavior',
                     'Single historical accepted prefix; possible gate saturation; no I-enhancement claim'])
    study.store_new(OUT/'independent-execution-review.json',report)
    study.store_new(OUT/'execution-preflight.json',dict(passed=True,plan_sha256=checked['plan_sha256'],
        paid_execution_authorized=False,hard_limit=100,maximum_scheduled_calls=88,
        requires_separate_later_resume_authorization=True,
        independent_review_sha256=study.sha(OUT/'independent-execution-review.json'),
        source_review_sha256=study.sha(OUT/'independent-source-review.json'),model_calls=0,node_jobs=0))
    print(json.dumps(report))


if __name__=='__main__':main()
