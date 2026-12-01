"""48 model continuations on openly researcher-authored diagnostic fixtures."""
import json
import sys
import tempfile
from pathlib import Path

import feedback_compare as host
from feedback_compare import HOME,read,sha
from paired_slot_host import store_new
from execution_feedback_candidate import execute_two_stage as base_entry, execution_feedback as base_feedback
from execution_feedback_direction import execute_two_stage as direction_entry, execution_feedback as direction_feedback

OUT=HOME/'evidence/direction-probe50-20261122'
SOURCES=('direction_probe.py','DIRECTION_PROBE_PROTOCOL.md','DESIGN.md','feedback_compare.py',
         'execution_feedback_candidate.py','execution_feedback_direction.py','execution_feedback_v3.py',
         'execution_feedback_v2.py','engineering_calc.py','audit_water.py','paired_slot_host.py',
         'engineering_pi.mjs','water-pi.mjs','package-lock.json')
DISCLOSURE=('The supplied draft is a researcher-authored diagnostic fixture, not an earlier output '
            'from this session. Its correctness is unknown to you; verify it against the original files.\n')


def order(i):
    return ('base1','direction1','direction2','base2') if i%2==0 else ('direction1','base1','base2','direction2')


def continuation(case,fixture,task,arm):
    class Capture:
        def __init__(self):self.calls=[]
        def single(self,label,system,user):
            self.calls.append((label,system,user))
            return fixture if len(self.calls)==1 else None
    capture=Capture()
    (base_entry if arm=='base' else direction_entry)(capture,'capture',{'task':task},case)
    assert len(capture.calls)==2 and all(c[1]==task for c in capture.calls)
    return DISCLOSURE+capture.calls[1][2]


class Driver(host.Driver):
    def single(self,label,system,user):
        if not (OUT/'calls'/(label+'.request.json')).exists():
            assert len(list((OUT/'calls').glob('*.request.json'))) < 48
        return super().single(label,system,user)


def freeze():
    for folder in ('calls','source','traces','deliveries'):(OUT/folder).mkdir(parents=True,exist_ok=True)
    for name in SOURCES:
        path=OUT/'source'/name
        if not path.exists():path.write_bytes((HOME/name).read_bytes())
        assert sha(path)==sha(HOME/name)
    policy=read(HOME/'evidence/improver100-20261122/versions.json')['policies']['parent']
    store_new(OUT/'plan.json',dict(policy=policy,planned_requests=48,hard_budget=50,unused_budget=2,retries=0,
        independent_sources=12,artificial_fixtures=12,model_finals=48,arms=['base','direction'],
        source_hashes={name:sha(HOME/name) for name in SOURCES},
        target_origin_sha256=sha(HOME/'evidence/improver100-20261122/versions.json'),
        stop_after_batch=True))
    store_new(OUT/'lock.json',dict(plan_sha256=sha(OUT/'plan.json')))


def execute(driver,tasks,drafts,task):
    for i,(key,case) in enumerate(sorted(tasks.items())):
        fixture=drafts[key]
        store_new(OUT/'deliveries'/(key+'-fixture.json'),base_feedback(case,fixture)['resolved_artifact'])
        users={arm:continuation(case,fixture,task,arm) for arm in ('base','direction')}
        for slot in order(i):
            arm=slot[:-1]
            raw=driver.single(key+'-'+slot,task,users[arm])
            feedback=(base_feedback if arm=='base' else direction_feedback)(case,raw)
            store_new(OUT/'traces'/(key+'-'+slot+'.json'),feedback)
            store_new(OUT/'deliveries'/(key+'-'+slot+'.json'),feedback['resolved_artifact'])


def run(offline=False):
    plan=read(OUT/'plan.json')
    assert sha(OUT/'plan.json')==read(OUT/'lock.json')['plan_sha256']
    assert all(sha(HOME/n)==sha(OUT/'source'/n)==h for n,h in plan['source_hashes'].items())
    review=read(OUT/'preflight-review.json'); handoff=read(OUT/'handoff.json')
    assert review['approved'] and review['plan_sha256']==handoff['plan_sha256']==sha(OUT/'plan.json')
    for name in ('tasks','drafts'):
        assert handoff[name+'_sha256']==sha(OUT/'public'/(name+'.json'))
    tasks=read(OUT/'public/tasks.json'); drafts=read(OUT/'public/drafts.json')
    assert set(tasks)==set(drafts) and len(tasks)==12
    previous=host.OUT;host.OUT=OUT;driver=Driver(offline)
    try:execute(driver,tasks,drafts,plan['policy']['task'])
    finally:
        driver.close();host.OUT=previous
    files={p.name:sha(p) for p in sorted((OUT/'deliveries').glob('*.json'))}
    assert len(files)==60 and len(list((OUT/'calls').glob('*.request.json')))==48
    store_new(OUT/'results-seal.json',dict(plan_sha256=sha(OUT/'plan.json'),files=files,
        tasks_sha256=sha(OUT/'public/tasks.json'),drafts_sha256=sha(OUT/'public/drafts.json')))
    store_new(OUT/'execution-seal.json',dict(files={str(p.relative_to(OUT)):sha(p)
        for folder in ('calls','traces') for p in sorted((OUT/folder).glob('*.json'))}))
    store_new(OUT/'custodian-handoff.json',dict(plan_sha256=sha(OUT/'plan.json'),
        seal_sha256=sha(OUT/'results-seal.json'),results=str(OUT/'deliveries'),
        fixtures=12,model_finals=48,independent_sources=12))


def check():
    global OUT
    original=OUT
    sample=read(HOME/'evidence/improver100-20261122/improver-public/tasks.json')['T01']
    raw={'artifact':dict(amount=2.170000005,decision='release',evidence=['balance.csv'])}
    class Mock:
        def __init__(self):self.calls=[]
        def single(self,label,system,user):self.calls.append((label,system,user));return None
    driver=Mock()
    try:
        with tempfile.TemporaryDirectory(prefix='direction-probe-') as root:
            OUT=Path(root);(OUT/'deliveries').mkdir();(OUT/'traces').mkdir()
            tasks={f'T{i:02}':sample for i in range(1,13)}
            execute(driver,tasks,{key:raw for key in tasks},'fixed')
            assert len(driver.calls)==48 and len(list((OUT/'deliveries').glob('*.json')))==60
            for i in range(12):
                group=driver.calls[i*4:i*4+4]
                assert [c[0].split('-')[-1] for c in group]==list(order(i))
                users={c[0].split('-')[-1]:c[2] for c in group}
                assert users['base1']==users['base2'] and users['direction1']==users['direction2']
                assert all(c[1]=='fixed' and c[2].startswith(DISCLOSURE) for c in group)
                for user in users.values():
                    assert json.loads(user.split('\n')[-1])['execution']['resolved_artifact']==raw['artifact']
    finally:OUT=original
    print('48 model slots, 12 explicitly artificial fixtures, repeated inputs and null-final preservation verified.')


if __name__=='__main__':
    {'check':check,'freeze':freeze,'run':run,'audit':lambda:run(True)}[sys.argv[1]]()
