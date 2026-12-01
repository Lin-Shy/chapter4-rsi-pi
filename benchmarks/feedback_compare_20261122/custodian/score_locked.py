"""Offline independent scoring and transmission audit of the sealed 50 slots."""
import sys
from oracle import PACK, PI, read, put, digest, vault, reference, assess, Fraction

OUT = PI / 'evidence/feedback-compare50-20261122'
SLOTS = ('draft', 'old1', 'old2', 'new1', 'new2')


def sha(path):
    return digest(path.read_bytes())


def main():
    v = vault()
    tasks = v['public']['tasks']
    plan = read(OUT/'plan.json')
    plan_hash = sha(OUT/'plan.json')
    seal_hash = sha(OUT/'results-seal.json')
    assert plan_hash == read(PACK/'custodian/lock-pin.json')['plan_sha256']
    hand = read(OUT/'custodian-handoff.json')
    assert hand['plan_sha256'] == plan_hash and hand['seal_sha256'] == seal_hash
    seal = read(OUT/'results-seal.json')
    execution = read(OUT/'execution-seal.json')
    assert execution['plan_sha256'] == seal['plan_sha256'] == plan_hash
    assert execution['results_seal_sha256'] == seal_hash
    assert read(OUT/'public/tasks.json') == tasks
    assert sha(OUT/'public/tasks.json') == seal['tasks_sha256']
    labels = {f'{t}-{s}' for t in tasks for s in SLOTS}
    assert set(seal['files']) == {x+'.json' for x in labels}
    expected_execution = {f'calls/{x}.{kind}.json' for x in labels for kind in ('request','response')}
    expected_execution |= {f'traces/{x}.json' for x in labels}
    assert {x.replace('\\','/') for x in execution['files']} == expected_execution
    for name, h in execution['files'].items():
        assert sha(OUT/name) == h
    for name, h in seal['files'].items():
        assert sha(OUT/'deliveries'/name) == h
    assert {p.name for p in (OUT/'calls').iterdir()} == {
        f'{x}.{k}.json' for x in labels for k in ('request','response')}
    for name, h in plan['source_hashes'].items():
        assert sha(OUT/'source'/name) == sha(PI/name) == h
    sys.path.insert(0, str(OUT/'source'))
    from feedback_compare import prompts, old_feedback, new_feedback, decode
    groups, costs, sessions, thresholds = {}, {}, set(), {}
    for t,c in tasks.items():
        truth, decision = reference(c)
        assert str(truth) == v['labels'][t]['amount_fraction']
        assert decision == v['labels'][t]['decision']
        gap = Fraction(str(c['settings']['capacity_L'])) - truth
        thresholds[t] = {'capacity_minus_truth':str(gap),
            'relation':v['labels'][t]['capacity_relation'],
            'distance':'equal' if gap == 0 else 'near' if abs(gap) <= Fraction(1,10**8) else 'far'}
    for slot in SLOTS:
        fields = {}
        cost = dict(requests=0, network_calls=0, failures=0, parse_failures=0, ms=0,
                    input=0, output=0, cacheRead=0, cacheWrite=0)
        for t,c in tasks.items():
            label = f'{t}-{slot}'
            req = read(OUT/'calls'/f'{label}.request.json')
            res = read(OUT/'calls'/f'{label}.response.json')
            draft = decode(read(OUT/'calls'/f'{t}-draft.response.json')['output'])
            expected = prompts(c) if slot == 'draft' else prompts(c,draft,slot[:-1])
            assert req == dict(system=plan['policy']['task'],user=expected)
            sent = res['sent']
            assert sent['messages'] == [dict(role='system',content=req['system']),dict(role='user',content=req['user'])]
            assert sent['max_tokens']==1200 and sent['temperature']==0 and sent['thinking']=={'type':'disabled'}
            assert sent['model']=='deepseek-v4.1-flash'
            assert res['session'] not in sessions
            sessions.add(res['session'])
            assert res['calls']==1 and res['httpStatus']==200 and res['stop']=='stop' and res['transportError'] is None
            raw = decode(res['output'])
            feedback = (new_feedback if slot.startswith('new') else old_feedback)(c,raw)
            assert feedback == read(OUT/'traces'/f'{label}.json')
            delivery = read(OUT/'deliveries'/f'{label}.json')
            assert delivery == feedback['resolved_artifact']
            fields[t] = assess(c,delivery)
            cost['requests'] += 1
            cost['network_calls'] += res['calls']
            cost['parse_failures'] += raw is None
            cost['ms'] += res['ms']
            for k in ('input','output','cacheRead','cacheWrite'):
                cost[k] += res['usage'][k]
        groups[slot] = {'task_fields':fields,'task_passes':sum(all(f.values()) for f in fields.values()),'denominator':10}
        costs[slot] = cost
    def passed(slot,t):
        return all(groups[slot]['task_fields'][t].values())
    strata = {}
    for axis, mapping in [('family',v['families']),('threshold_distance',{t:x['distance'] for t,x in thresholds.items()}),
                          ('capacity_relation',{t:x['relation'] for t,x in thresholds.items()})]:
        strata[axis] = {value:{s:{'passes':sum(passed(s,t) for t in tasks if mapping[t]==value),
                                 'denominator':sum(mapping[t]==value for t in tasks)} for s in SLOTS}
                        for value in sorted(set(mapping.values()))}
    transitions = {s:{f'{a}_to_{b}':sum(passed('draft',t)==a and passed(s,t)==b for t in tasks)
                       for a in (False,True) for b in (False,True)} for s in SLOTS[1:]}
    paired = {t:{arm:sum(passed(arm+str(i),t) for i in (1,2)) for arm in ('old','new')} for t in tasks}
    repeats = {arm:{'discordant_sources':[t for t in tasks if passed(arm+'1',t)!=passed(arm+'2',t)]} for arm in ('old','new')}
    result = dict(plan_sha256=plan_hash,seal_sha256=seal_hash,groups=groups,physical_sources=10,
        families=v['families'],thresholds=thresholds,strata=strata,transitions=transitions,paired_source_pass_counts=paired,repeats=repeats)
    audit = dict(plan_sha256=plan_hash,seal_sha256=seal_hash,execution_seal_sha256=sha(OUT/'execution-seal.json'),
        sealed_execution_files=150,delivery_files=50,unique_sessions=len(sessions),costs=costs,
        totals={k:sum(c[k] for c in costs.values()) for k in costs['draft']},
        shared_draft_replay=True,repeat_user_identity=True,actual_sent_matches_request=True,
        retries=0,unknown_calls=0,physical_sources=10,newly_exposed_sources=10,
        scorer_sha256=sha(__file__ and PACK/'custodian/score_locked.py'))
    for root in (OUT,PACK/'custodian'):
        put(root/'independent-grades.json',result)
        put(root/'independent-execution-audit.json',audit)
    print({s:groups[s]['task_passes'] for s in SLOTS})
    print(audit['totals'])
    print(strata)
    print(transitions, repeats, paired)


if __name__ == '__main__':
    main()
