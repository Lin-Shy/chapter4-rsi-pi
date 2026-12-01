"""Run only after all model deliveries and execution records are sealed."""
import sys
from oracle import PACK,PI,read,put,digest,vault,assess

OUT=PI/'evidence/direction-probe50-20261122'
SLOTS=('base1','base2','direction1','direction2')


def sha(p):return digest(p.read_bytes())


def main():
    hand=read(OUT/'custodian-handoff.json')
    seal=read(OUT/'results-seal.json');execution=read(OUT/'execution-seal.json')
    plan_sha=sha(OUT/'plan.json');seal_sha=sha(OUT/'results-seal.json')
    assert plan_sha==hand['plan_sha256']==seal['plan_sha256']==read(PACK/'custodian/lock-pin.json')['plan_sha256']
    assert seal_sha==hand['seal_sha256']
    v=vault();tasks=v['public']['tasks'];drafts=v['public']['drafts']
    for name in ('tasks','drafts'):
        assert read(OUT/'public'/f'{name}.json')==v['public'][name]
        assert sha(OUT/'public'/f'{name}.json')==seal[name+'_sha256']
    expected={f'{t}-{s}.json' for t in tasks for s in ('fixture',*SLOTS)}
    assert set(seal['files'])==expected
    for n,h in seal['files'].items():assert sha(OUT/'deliveries'/n)==h
    assert all(sha(OUT/n)==h for n,h in execution['files'].items())
    expected_calls={f'{t}-{s}' for t in tasks for s in SLOTS}
    actual_requests={p.name.removesuffix('.request.json') for p in (OUT/'calls').glob('*.request.json')}
    assert actual_requests==expected_calls
    assert {n.replace('\\','/') for n in execution['files']}=={
        str(p.relative_to(OUT)).replace('\\','/') for folder in ('calls','traces') for p in (OUT/folder).glob('*.json')}
    plan=read(OUT/'plan.json')
    for n,h in plan['source_hashes'].items():assert sha(OUT/'source'/n)==sha(PI/n)==h
    sys.path.insert(0,str(OUT/'source'))
    from direction_probe import continuation,base_feedback,direction_feedback
    from audit_water import decode
    groups={};costs={};sessions=set();missing=[];parse_failed=[]
    for slot in ('fixture',*SLOTS):
        fields={}
        costs[slot]=dict(requests=0,responses=0,network_calls=0,unknown_network_calls=0,failures=0,unknown_usage=0,input=0,output=0,cacheRead=0,cacheWrite=0,ms=0)
        for t,c in tasks.items():
            delivered=read(OUT/'deliveries'/f'{t}-{slot}.json')
            if slot=='fixture':
                assert delivered==base_feedback(c,drafts[t])['resolved_artifact']
            else:
                arm=slot[:-1];label=f'{t}-{slot}';cost=costs[slot]
                req=read(OUT/'calls'/f'{label}.request.json')
                assert req==dict(system=plan['policy']['task'],user=continuation(c,drafts[t],plan['policy']['task'],arm))
                cost['requests']+=1
                rp=OUT/'calls'/f'{label}.response.json'
                raw=None
                if rp.exists():
                    response=read(rp);cost['responses']+=1
                    sent=response['sent']
                    assert sent['messages']==[dict(role='system',content=req['system']),dict(role='user',content=req['user'])]
                    assert sent['model']=='deepseek-v4.1-flash' and sent['max_tokens']==1200 and sent['temperature']==0 and sent['thinking']==dict(type='disabled')
                    assert response['session'] not in sessions;sessions.add(response['session'])
                    assert response.get('calls') in (0,1,None)
                    if response.get('calls') is None:cost['unknown_network_calls']+=1
                    else:cost['network_calls']+=response['calls']
                    if response.get('httpStatus')==200 and response.get('stop')!='error':
                        raw=decode(response.get('output',''))
                        if raw is None:parse_failed.append(label)
                    else:cost['failures']+=1
                    usage=response.get('usage')
                    if not usage:cost['unknown_usage']+=1
                    else:
                        for k in ('input','output','cacheRead','cacheWrite'):cost[k]+=usage[k]
                    cost['ms']+=response.get('ms',0)
                else:
                    missing.append(label);cost['failures']+=1;cost['unknown_usage']+=1;cost['unknown_network_calls']+=1
                trace=(base_feedback if arm=='base' else direction_feedback)(c,raw)
                assert trace==read(OUT/'traces'/f'{label}.json') and delivered==trace['resolved_artifact']
            fields[t]=assess(c,delivered)
        groups[slot]=dict(task_fields=fields,task_passes=sum(all(x.values()) for x in fields.values()),denominator=12,artificial_input=(slot=='fixture'))
    def passed(s,t):return all(groups[s]['task_fields'][t].values())
    assert groups['fixture']['task_passes']==6
    strata={}
    for axis,mapping in [('family',v['families']),('seed_condition',{t:l['condition'] for t,l in v['labels'].items()}),
                         ('reported_direction',{t:l['reported_direction'] for t,l in v['labels'].items()})]:
        strata[axis]={value:{s:dict(passes=sum(passed(s,t) for t in tasks if mapping[t]==value),denominator=sum(mapping[t]==value for t in tasks)) for s in ('fixture',*SLOTS)} for value in sorted(set(mapping.values()))}
    transitions={s:{f'{a}_to_{b}':sum(passed('fixture',t)==a and passed(s,t)==b for t in tasks) for a in (False,True) for b in (False,True)} for s in SLOTS}
    result=dict(plan_sha256=plan_sha,seal_sha256=seal_sha,groups=groups,families=v['families'],
        seed_conditions=v['labels'],strata=strata,transitions=transitions,physical_sources=12,
        artificial_fixtures=12,model_finals=48,fixture_is_not_agent_baseline=True,
        per_source={t:{a:sum(passed(a+str(i),t) for i in (1,2)) for a in ('base','direction')} for t in tasks},
        repeat_discordance={a:[t for t in tasks if passed(a+'1',t)!=passed(a+'2',t)] for a in ('base','direction')})
    audit=dict(plan_sha256=plan_sha,seal_sha256=seal_sha,execution_seal_sha256=sha(OUT/'execution-seal.json'),
        scorer_sha256=sha(PACK/'custodian/score_locked.py'),costs=costs,totals={k:sum(costs[s][k] for s in SLOTS) for k in costs['base1']},
        missing=missing,parse_failed=parse_failed,unique_sessions=len(sessions),unused_budget=2,
        repeated_inputs_verified=True,same_fixture_verified=True,disclosure_verified=True,
        maintenance_model_calls=0,maintenance_jobs=0)
    for root in (OUT,PACK/'custodian'):
        put(root/'independent-grades.json',result);put(root/'independent-execution-audit.json',audit)
    print({s:g['task_passes'] for s,g in groups.items()});print(audit['totals'])


if __name__=='__main__':main()
