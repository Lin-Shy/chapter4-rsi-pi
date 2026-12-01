"""Standard-library-only equivalence, historical replay and pending-rule preparation."""
import ast
import copy
import hashlib
import itertools
import json
from pathlib import Path

from gate_replay_core import (FIELDS, replay_original, shadow_four_source_single,
                              shadow_four_source_repeated, next_policy)

HOME = Path(__file__).resolve().parent
OUT = HOME/'evidence/gate-readiness-20261122'


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def policy_id(policy):
    return hashlib.sha256(json.dumps(policy,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def panel(parent_bits, child_bits, repeat=0):
    return [dict(source_id=f'S{i}', **{role:dict(fields=dict(zip(FIELDS, bits[i*3:i*3+3])),
                 artifact_present=True, observation_id=f'{repeat}:{role}:{i}')
                 for role,bits in (('parent',parent_bits),('candidate',child_bits))})
            for i in range(len(parent_bits)//3)]


def original_ast(path):
    tree=ast.parse(path.read_text(encoding='utf8'))
    selected={}
    for node in ast.walk(tree):
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            key=node.targets[0].id
            if key in ('retain','gain','accepted'):
                if key in selected:raise ValueError('Ambiguous frozen gate assignment')
                selected[key]=node
    assert set(selected)=={'retain','gain','accepted'}
    return compile(ast.Module(body=[selected[k] for k in ('retain','gain','accepted')],type_ignores=[]),str(path),'exec')


def expect_invalid(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('Malformed or duplicated evidence was accepted')


def main():
    batches=[('consistent50-20261122','consistent_study.py',[('round1','round2')]),
             ('loopfix50-20261122','loopfix_study.py',[('round1','round2')]),
             ('trajectories100-20261122','trajectories_study.py',
              [('A-round1','A-round2'),('B-round1','B-round2')])]
    patterns=list(itertools.product((False,True),repeat=6))
    hashes={};equivalence=0;historical=[];links=[]
    for batch,script,histories in batches:
        root=HOME/'evidence'/batch
        plan=read(root/'plan.json');source=root/'source'/script
        assert sha(source)==plan['hashes'][script]
        hashes[str(source.relative_to(HOME))]=sha(source)
        hashes[str((root/'plan.json').relative_to(HOME))]=sha(root/'plan.json')
        frozen=original_ast(source)
        for old in patterns:
            for new in patterns:
                p=panel(old,new)
                gates=[{role:dict(fields=row[role]['fields'],success=all(row[role]['fields'].values()))
                        for role in ('parent','candidate')} for row in p]
                for valid,changed in itertools.product((False,True),repeat=2):
                    env=dict(gates=gates,child={'ok':True} if valid else None,
                             candidate={'id':1 if changed else 0},active={'id':0})
                    exec(frozen,env)
                    result=replay_original(p,proposal_valid=valid,policy_changed=changed)
                    assert (result['retained'],result['gain'],result['eligible']) == (env['retain'],env['gain'],env['accepted'])
                    equivalence+=1
        for labels in histories:
            previous=None
            for label in labels:
                decision_path=root/'events'/(label+'-decision.json');decision=read(decision_path)
                hashes[str(decision_path.relative_to(HOME))]=sha(decision_path)
                observed=[]
                for j in (0,1):
                    row=dict(source_id=f'G{j}')
                    for role in ('parent','candidate'):
                        file=root/'events'/f'{label}-gate{j}-{role}.json';event=read(file)
                        assert event['success']==all(event['fields'].values())
                        assert event['policy']==policy_id(decision[role])
                        hashes[str(file.relative_to(HOME))]=sha(file)
                        row[role]=dict(fields=event['fields'],artifact_present=isinstance(event['artifact'],dict),
                                       observation_id=str(file.relative_to(HOME)))
                    observed.append(row)
                result=replay_original(observed,proposal_valid=not decision['issues'],
                                       policy_changed=decision['parent']!=decision['candidate'])
                assert result['eligible']==decision['accepted']
                assert result['retained']==decision['retained'] and result['gain']==decision['gain']
                current_path=root/'events'/(label+'-current.json');current=read(current_path)
                hashes[str(current_path.relative_to(HOME))]=sha(current_path)
                assert current['policy']==policy_id(decision['parent'])
                if previous is not None:
                    expected=next_policy(previous['parent'],previous['candidate'],previous['accepted'])
                    assert decision['parent']==expected
                    calls=root/label[0]/'calls' if batch.startswith('trajectories') else root/'calls'
                    checked=[]
                    for suffix,field in (('current-draft','task'),('current-final','task'),('proposal','improve')):
                        request=calls/f'{label}-{suffix}.request.json'
                        assert read(request)['system']==expected[field]
                        hashes[str(request.relative_to(HOME))]=sha(request)
                        response=request.with_name(request.name.replace('.request.','.response.'))
                        assert read(response)['sent']['messages'][0]['content']==expected[field]
                        hashes[str(response.relative_to(HOME))]=sha(response)
                        checked.append(suffix)
                    links.append(dict(batch=batch,next_round=label,prior_accepted=previous['accepted'],
                                      expected_policy_id=policy_id(expected),actual_policy_id=current['policy'],
                                      actual_transmitted_roles=checked))
                historical.append(dict(batch=batch,round=label,recorded_acceptance=decision['accepted'],**result))
                previous=decision
    good=panel((False,True,True)*4,(True,True,True)*4,0)
    repeat=panel((False,True,True)*4,(True,True,True)*4,1)
    shadow=shadow_four_source_repeated([good,repeat],proposal_valid=True,policy_changed=True)
    assert shadow['shadow_eligible'] and not shadow['deployment_authorized']
    single=shadow_four_source_single(good,proposal_valid=True,policy_changed=True)
    assert single['shadow_eligible'] and not single['deployment_authorized']
    bad=copy.deepcopy(repeat);bad[0]['candidate']['fields']['decision']=False
    assert not shadow_four_source_repeated([good,bad],proposal_valid=True,policy_changed=True)['shadow_eligible']
    assert not shadow_four_source_single(bad,proposal_valid=True,policy_changed=True)['shadow_eligible']
    expect_invalid(lambda:shadow_four_source_repeated([good,good],proposal_valid=True,policy_changed=True))
    expect_invalid(lambda:shadow_four_source_repeated([good],proposal_valid=True,policy_changed=True))
    changed_source=copy.deepcopy(repeat);changed_source[0]['source_id']='other'
    expect_invalid(lambda:shadow_four_source_repeated([good,changed_source],proposal_valid=True,policy_changed=True))
    original=panel((False,True,True)*2,(True,True,True)*2)
    for mutation in ('short_panel','duplicate_source','missing_field','nonboolean_field','missing_with_pass'):
        p=copy.deepcopy(original)
        if mutation=='short_panel':p.pop()
        elif mutation=='duplicate_source':p[1]['source_id']=p[0]['source_id']
        elif mutation=='missing_field':del p[0]['parent']['fields']['amount']
        elif mutation=='nonboolean_field':p[0]['parent']['fields']['amount']=0
        else:p[0]['parent']['artifact_present']=False
        expect_invalid(lambda:replay_original(p,proposal_valid=True,policy_changed=True))
    # Preserve original failure semantics: missing is scored false, not an invented veto.
    missing=panel((False,False,False,True,True,True),(True,True,True)*2)
    missing[0]['parent']['artifact_present']=False
    assert replay_original(missing,proposal_valid=True,policy_changed=True)['eligible']
    for name in ('gate_replay_core.py','check_gate_replay.py'):hashes[name]=sha(HOME/name)
    report=dict(model_calls=0,standard_library_only=True,production_integrated=False,
                frozen_ast_equivalence_cases=equivalence,historical_decisions=historical,
                next_round_identity_links=links,shadow_design_enabled=False,
                synthetic_shadow_checks_passed=True,original_missing_semantics_preserved=True,input_hashes=hashes)
    OUT.mkdir(exist_ok=True)
    (OUT/'audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(equivalence_cases=equivalence,historical_decisions=len(historical),
        accepted=sum(r['recorded_acceptance'] for r in historical),next_round_links=len(links),
        accepted_then_loaded=sum(r['prior_accepted'] for r in links),model_calls=0)))


if __name__=='__main__':main()
