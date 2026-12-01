"""Fifty-slot shared-draft feedback comparison. No grading or policy updates."""
import json
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

from audit_water import decode
from paired_slot_host import store_new
from engineering_calc import GUIDE
from execution_feedback_v3 import SCHEMA, execution_feedback as old_feedback
from execution_feedback_candidate import execution_feedback as new_feedback

HOME = Path(__file__).resolve().parent
OUT = HOME / 'evidence/feedback-compare50-20261122'
SOURCES = ('feedback_compare.py', 'FEEDBACK_COMPARE_PROTOCOL.md', 'DESIGN.md',
           'execution_feedback_candidate.py', 'execution_feedback_v3.py',
           'execution_feedback_v2.py', 'engineering_calc.py', 'audit_water.py',
           'paired_slot_host.py', 'engineering_pi.mjs', 'water-pi.mjs', 'package-lock.json')


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prompts(case, raw=None, arm=None):
    if arm is None:
        return (case['contract']+'\nTask settings: '+json.dumps(case['settings'])+
                '\n'+GUIDE+'\n'+SCHEMA+'\n'+json.dumps(case['files']))
    feedback = (old_feedback if arm == 'old' else new_feedback)(case, raw)
    if arm == 'old':
        prefix = ('Review the actual calculator results and internal consistency issues using original files. '
                  'Return exactly one JSON object with artifact and optional witnesses; no prose or Markdown. ')
    else:
        prefix = ('Review the executed calculator results and the recheck_actions. '
                  'Threshold ambiguity and optional witness warnings are not proof of a wrong answer. '
                  'Use original files to resolve them. Return exactly one JSON object with artifact '
                  'and optional witnesses; no prose or Markdown. ')
    return prefix+SCHEMA+'\n'+GUIDE+'\n'+json.dumps(dict(execution=feedback, files=case['files']))


def order(index):
    return ('old1','new1','new2','old2') if index % 2 == 0 else ('new1','old1','old2','new2')


class Driver:
    def __init__(self, offline=False):
        self.offline = offline
        self.proc = None

    def single(self, label, system, user):
        req = OUT / 'calls' / (label+'.request.json')
        res = OUT / 'calls' / (label+'.response.json')
        payload = dict(system=system, user=user)
        assert len((system+user).encode()) <= 24000
        if req.exists():
            assert read(req) == payload
        else:
            assert not self.offline and len(list((OUT/'calls').glob('*.request.json'))) < 50
            store_new(req, payload)
            try:
                if self.proc is None:
                    self.proc = subprocess.Popen(['node','engineering_pi.mjs'],cwd=HOME,
                        stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf8')
                self.proc.stdin.write(json.dumps(payload)+'\n')
                self.proc.stdin.flush()
                line = self.proc.stdout.readline()
                if not line:
                    raise RuntimeError('No response from charged slot')
                response = json.loads(line)
                assert response.get('calls') in (None, 0, 1)
                store_new(res, response)
            except (OSError, RuntimeError, ValueError) as exc:
                store_new(OUT/'calls'/(label+'.failure.json'), dict(error_type=type(exc).__name__))
                self.close()
        response = read(res) if res.exists() else {}
        if response.get('httpStatus') == 200 and response.get('stop') != 'error':
            return decode(response.get('output',''))
        return None

    def close(self):
        if self.proc is not None:
            proc, self.proc = self.proc, None
            try:
                proc.stdin.close()
                proc.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
                proc.wait(timeout=5)


def freeze():
    for name in ('calls','source','traces','deliveries'):
        (OUT/name).mkdir(parents=True, exist_ok=True)
    policy = read(HOME/'evidence/improver100-20261122/versions.json')['policies']['parent']
    for name in SOURCES:
        dest = OUT/'source'/name
        if not dest.exists():
            dest.write_bytes((HOME/name).read_bytes())
        assert sha(dest) == sha(HOME/name)
    store_new(OUT/'plan.json',dict(policy=policy, max_requests=50, retries=0,
        source_count=10, expected_drafts=10, expected_finals=40,
        source_hashes={n:sha(HOME/n) for n in SOURCES},
        target_origin_sha256=sha(HOME/'evidence/improver100-20261122/versions.json'),
        order_odd=list(order(0)),order_even=list(order(1))))
    store_new(OUT/'lock.json',dict(plan_sha256=sha(OUT/'plan.json')))


def execute(driver, tasks, task):
    for index,(key,case) in enumerate(sorted(tasks.items())):
        raw = driver.single(key+'-draft',task,prompts(case))
        draft = old_feedback(case, raw)
        store_new(OUT/'traces'/(key+'-draft.json'), draft)
        store_new(OUT/'deliveries'/(key+'-draft.json'),draft['resolved_artifact'])
        for slot in order(index):
            arm = slot[:-1]
            final = driver.single(key+'-'+slot,task,prompts(case,raw,arm))
            feedback = (old_feedback if arm == 'old' else new_feedback)(case, final)
            store_new(OUT/'traces'/(key+'-'+slot+'.json'),feedback)
            store_new(OUT/'deliveries'/(key+'-'+slot+'.json'),feedback['resolved_artifact'])


def run(offline=False):
    plan = read(OUT/'plan.json')
    assert sha(OUT/'plan.json') == read(OUT/'lock.json')['plan_sha256']
    assert all(sha(HOME/n)==sha(OUT/'source'/n)==h for n,h in plan['source_hashes'].items())
    approval = read(OUT/'preflight-review.json')
    assert approval['approved'] and approval['plan_sha256'] == sha(OUT/'plan.json')
    handoff = read(OUT/'handoff.json')
    assert handoff['plan_sha256'] == sha(OUT/'plan.json')
    assert handoff['tasks_sha256'] == sha(OUT/'public/tasks.json')
    tasks = read(OUT/'public/tasks.json')
    assert len(tasks) == 10
    driver = Driver(offline)
    try:
        execute(driver,tasks,plan['policy']['task'])
    finally:
        driver.close()
    files = {p.name:sha(p) for p in sorted((OUT/'deliveries').glob('*.json'))}
    assert len(files) == 50 and len(list((OUT/'calls').glob('*.request.json'))) == 50
    store_new(OUT/'results-seal.json',dict(plan_sha256=sha(OUT/'plan.json'),
        tasks_sha256=sha(OUT/'public/tasks.json'),files=files))
    store_new(OUT/'custodian-handoff.json',dict(plan_sha256=sha(OUT/'plan.json'),
        seal_sha256=sha(OUT/'results-seal.json'),results=str(OUT/'deliveries'),
        pattern='TID-draft.json and TID-{old1,old2,new1,new2}.json',
        physical_sources=10,drafts=10,finals=40,model_request_slots=50))


def check():
    global OUT
    actual = OUT
    sample = read(HOME/'evidence/improver100-20261122/improver-public/tasks.json')['T01']
    class Mock:
        def __init__(self): self.calls=[]
        def single(self,label,system,user):
            self.calls.append((label,system,user))
            return None if label.startswith('T01') else dict(artifact=dict(amount=2.170000005,
                                                   decision='release',evidence=['balance.csv']))
    driver = Mock()
    try:
        with tempfile.TemporaryDirectory(prefix='feedback-compare-') as folder:
            OUT = Path(folder)
            (OUT/'traces').mkdir(); (OUT/'deliveries').mkdir()
            execute(driver,{f'T{i:02}':sample for i in range(1,11)},'fixed')
            assert len(driver.calls)==50 and len(list((OUT/'deliveries').glob('*.json')))==50
            for i in range(10):
                group=driver.calls[5*i:5*i+5]
                assert [g[0].split('-')[-1] for g in group]==['draft',*order(i)]
                users={g[0].split('-')[-1]:g[2] for g in group}
                assert users['old1']==users['old2'] and users['new1']==users['new2']
                assert all(g[1]=='fixed' for g in group)
    finally: OUT=actual
    print('50 mock slots, fixed task, shared draft, repeat identity and missing-draft continuation passed.')


if __name__ == '__main__':
    {'check':check,'freeze':freeze,'run':run,'audit':lambda:run(True)}[sys.argv[1]]()
