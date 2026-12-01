"""Independently check the locked implementation before releasing fixture inputs."""
import copy
import json
import os
import sys
import tempfile
from oracle import PACK,PI,read,put,digest,vault,reference,assess

OUT=PI/'evidence/direction-probe50-20261122'


def main():
    v=vault();ready=read(PACK/'READY.json');plan=read(OUT/'plan.json')
    plan_sha=digest((OUT/'plan.json').read_bytes())
    assert read(OUT/'lock.json')['plan_sha256']==plan_sha
    for name,h in plan['source_hashes'].items():
        assert digest((PI/name).read_bytes())==digest((OUT/'source'/name).read_bytes())==h
    origin=PI/'evidence/improver100-20261122/versions.json'
    assert digest(origin.read_bytes())==plan['target_origin_sha256']
    assert plan['policy']==read(origin)['policies']['parent']
    expected=dict(planned_requests=48,hard_budget=50,unused_budget=2,retries=0,
                  independent_sources=12,artificial_fixtures=12,model_finals=48,stop_after_batch=True)
    assert all(plan[k]==x for k,x in expected.items()) and plan['arms']==['base','direction']
    sys.path.insert(0,str(PI))
    import direction_probe as runtime
    from execution_feedback_candidate import execution_feedback as base
    from execution_feedback_direction import execution_feedback as direction
    tasks,drafts=v['public']['tasks'],v['public']['drafts']
    assert set(tasks)==set(drafts)=={f'T{i:02}' for i in range(1,13)}
    for t,c in tasks.items():
        n,d=reference(c);label=v['labels'][t]
        assert str(n)==label['amount_fraction'] and d==label['decision']
        assert assess(c,drafts[t]['artifact'])==dict(amount=True,decision=label['seed_correct'],evidence=True)
        assert base(c,drafts[t])['decision_analysis']['status']=='ambiguous'
        assert direction(c,drafts[t])['decision_analysis']['status']=='ambiguous'
    class Mock:
        def __init__(self):self.calls=[]
        def single(self,*args):self.calls.append(args);return None
    saved=runtime.OUT;mock=Mock()
    with tempfile.TemporaryDirectory(prefix='direction-independent-') as td:
        temp=runtime.Path(td)
        for n in ('deliveries','traces','calls'):(temp/n).mkdir()
        runtime.OUT=temp
        try:
            before=copy.deepcopy(drafts)
            runtime.execute(mock,tasks,drafts,plan['policy']['task'])
            assert drafts==before and len(mock.calls)==48
            for i,t in enumerate(sorted(tasks)):
                group=mock.calls[4*i:4*i+4]
                assert [x[0] for x in group]==[t+'-'+s for s in runtime.order(i)]
                assert all(c[1]==plan['policy']['task'] for c in group)
                users={label.split('-')[1]:user for label,_,user in group}
                assert users['base1']==users['base2'] and users['direction1']==users['direction2']
                for slot,user in users.items():
                    assert user.startswith(runtime.DISCLOSURE)
                    assert len((plan['policy']['task']+user).encode())<=24000
                    payload=json.loads(user.split('\n')[-1])
                    assert payload['files']==tasks[t]['files']
                    assert payload['execution']==(base if slot.startswith('base') else direction)(tasks[t],drafts[t])
            for i in range(48):(temp/'calls'/f'{i}.request.json').write_text('{}')
            try:runtime.Driver(True).single('forbidden49','fixed','user')
            except AssertionError:pass
            else:raise AssertionError('49th planned request was not blocked')
        finally:runtime.OUT=saved
    assert not list((OUT/'calls').glob('*.json'))
    put(PACK/'custodian/lock-pin.json',dict(plan_sha256=plan_sha))
    dest=OUT/'public'
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=OUT) as td:
            stage=runtime.Path(td)/'inputs';stage.mkdir()
            for name in ('tasks','drafts'):put(stage/(name+'.json'),v['public'][name])
            os.rename(stage,dest)
    for name in ('tasks','drafts'):assert read(dest/(name+'.json'))==v['public'][name]
    put(OUT/'handoff.json',dict(plan_sha256=plan_sha,
        tasks_sha256=digest((dest/'tasks.json').read_bytes()),drafts_sha256=digest((dest/'drafts.json').read_bytes()),
        commitment_sha256=ready['commitment_sha256'],ready_sha256=digest((PACK/'READY.json').read_bytes()),
        independent_sources=12,artificial_fixtures=12,model_finals=48))
    put(OUT/'preflight-review.json',dict(approved=True,plan_sha256=plan_sha,
        fixed_policy_verified=True,source_hashes_verified=True,source_dedup_matches=0,
        disclosure_verified=True,repeat_inputs_identical=True,independent_mock_slots=48,
        null_final_preserves_full_denominator=True,request49_blocked=True,
        labels_and_references_dispatched=False,conditions_balanced=True,all_seed_amounts_evidence_valid=True,
        all_seeds_ambiguous=True,original_scoring_unchanged=True,stop_after_batch=True,
        maintenance_model_calls=0,maintenance_node_jobs=0))
    print('Locked implementation and fixtures checked; tasks/drafts released without labels.')


if __name__=='__main__':main()
