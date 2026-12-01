"""Bind a real accepted task update and its pre-update control; no paid calls."""
import hashlib
import json
from pathlib import Path

HOME=Path(__file__).resolve().parent
ROOT=HOME/'evidence/consistent50-20261122'
OUT=HOME/'evidence/continuation-reset-preparation-20261122'


def read(path):return json.loads(path.read_bytes())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def identity(obj):return hashlib.sha256(json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def main():
    decision=read(ROOT/'events/round1-decision.json')
    assert decision['accepted'] and not decision['issues']
    reset,carry=decision['parent'],decision['candidate']
    assert reset['task']!=carry['task']
    assert {k:v for k,v in reset.items() if k!='task'}=={k:v for k,v in carry.items() if k!='task'}
    assert read(ROOT/'versions.json')['policies']['evolved']==carry
    assert read(ROOT/'events/round2-current.json')['policy']==identity(carry)
    requests=[]
    for suffix,field in (('current-draft','task'),('current-final','task'),('proposal','improve')):
        request=ROOT/'calls'/f'round2-{suffix}.request.json'
        response=request.with_name(request.name.replace('.request.','.response.'))
        assert read(request)['system']==carry[field]
        assert read(response)['sent']['messages'][0]['content']==carry[field]
        requests.extend([request,response])
    bindings=[ROOT/'events/round1-decision.json',ROOT/'versions.json',ROOT/'events/round2-current.json',
              HOME/'CONTINUATION_RESET_PREPARATION.md',Path(__file__),*requests]
    result=dict(status='offline_preparation_only',model_calls=0,gate_changed=False,
        selected_by='first accepted task-only update in the nominated consistent50 lineage; not best test score',
        policies=dict(carry=carry,reset=reset),policy_ids=dict(carry=identity(carry),reset=identity(reset)),
        non_task_fields_identical=True,prior_acceptance_and_actual_next_round_verified=True,
        planned_calls=dict(development_per_arm=11,development_total=22,proposal_repairs_max=2,
                           all_four_checkpoints_eight_sources_two_stages=64,
                           normal_total=86,with_repairs=88),
        budget_allocated=False,new_sources_created=False,production_enabled=False,
        bindings={str(p.relative_to(HOME)):sha(p) for p in bindings})
    OUT.mkdir(exist_ok=True)
    (OUT/'startpoints.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(model_calls=0,non_task_fields_identical=True,real_loaded_accepted_parent=True,
                         normal_calls_if_future_authorized=86,max_with_proposal_repairs=88)))


if __name__=='__main__':main()
