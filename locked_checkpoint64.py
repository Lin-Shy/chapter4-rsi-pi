"""Separate, unstarted evaluation wave; never resumes or rewrites the stopped run."""
import json
import subprocess
import sys
from pathlib import Path

import continuation_reset100 as original
import guarded_continuation_reset100 as guard

HOME = original.HOME
OLD = original.OUT
OUT = HOME/'evidence/locked-checkpoint64-20261122'


def freeze():
    original.preflight()
    if not (OLD/'STOP.json').exists():
        raise ValueError('Expected preserved stopped original wave')
    OUT.mkdir(exist_ok=True)
    for name in ('calls','events'):
        (OUT/name).mkdir(exist_ok=True)
    bindings = dict(original.read(OLD/'plan.json')['bindings'])
    paths = [HOME/name for name in ('locked_checkpoint64.py','LOCKED_CHECKPOINT64_PROTOCOL.md',
        'guarded_continuation_reset100.py','pi_offline_transport.mjs')]
    paths += [OLD/name for name in ('plan.json','versions.json','source-pack.json','scoring.py',
        'scoring-reference.json','independent-runtime-exposure.json','independent-stopped-lock.json',
        'STOP.json','guard-independent-review.json','resume-manifest.json')]
    for path in paths:
        bindings[str(path.relative_to(HOME))] = original.sha(path)
    policies = original.read(OLD/'versions.json')['policies']
    if set(policies)!=set(original.CHECKPOINTS):
        raise ValueError('All four frozen checkpoints required')
    schedule = []
    for index,key in enumerate(sorted(original.read(OLD/'source-pack.json')['evaluation'])):
        order = original.CHECKPOINTS[index%4:]+original.CHECKPOINTS[:index%4]
        for checkpoint in order:
            schedule.append(dict(source=key,checkpoint=checkpoint,label=f'wave2-{key}-{checkpoint}'))
    original.store_new(OUT/'plan.json',dict(batch='locked-checkpoint64-20261122',hard_limit=64,
        expected_requests=64,old_request_slots=25,old_stop_preserved=True,paid_execution_authorized=False,
        policies=policies,schedule=schedule,bindings=bindings))
    return preflight()


def preflight():
    plan = original.read(OUT/'plan.json')
    for name,digest in plan['bindings'].items():
        if original.sha(HOME/name)!=digest:
            raise ValueError('Bound evidence changed: '+name)
    if plan['hard_limit']!=64 or len(plan['schedule'])!=32:
        raise ValueError('Invalid independent evaluation schedule')
    return dict(plan_sha256=original.sha(OUT/'plan.json'),request_limit=64,positions=32,paid_calls=0)


def probe():
    preflight()
    before = guard.memory()
    if not before['acceptable']:
        raise guard.Halt('Insufficient memory')
    result = subprocess.run(['node','--import','./pi_offline_transport.mjs','engineering_pi.mjs'],
        cwd=HOME,input=json.dumps(dict(system='Offline preflight system',user='Offline preflight input'))+'\n',
        capture_output=True,text=True,encoding='utf8',timeout=60)
    if result.returncode or result.stderr.strip():
        raise RuntimeError('Offline normal-entry probe failed')
    response = json.loads(result.stdout)
    if response.get('httpStatus')!=200 or response.get('stop')!='stop' or response.get('calls')!=1:
        raise RuntimeError('Offline response mismatch')
    import consistent_study
    after = guard.memory()
    if not after['acceptable']:
        raise guard.Halt('Insufficient memory')
    original.store_new(OUT/'pi-host-preflight.json',dict(utc=guard.timestamp(),before=before,after=after,
        plan_sha256=original.sha(OUT/'plan.json'),paid_calls=0,mock_fetches=1,normal_entry=True))


def require_resume():
    checked = preflight()
    review = original.read(OUT/'execution-preflight.json')
    authorization = original.read(OUT/'resume-authorization.json')
    probe_record = original.read(OUT/'pi-host-preflight.json')
    if not (review.get('passed') is True and authorization.get('resume_paid_execution') is True
            and authorization.get('batch')=='locked-checkpoint64-20261122'
            and authorization.get('hard_limit')==64 and authorization.get('authorization_evidence')
            and authorization.get('pi_host_preflight_sha256')==original.sha(OUT/'pi-host-preflight.json')
            and authorization.get('plan_sha256')==review.get('plan_sha256')==probe_record.get('plan_sha256')==checked['plan_sha256']):
        raise PermissionError('New-wave independent review and explicit authorization required')


class EvaluationDriver(guard.GuardedDriver):
    def single(self,label,system,user):
        plan = original.read(OUT/'plan.json')
        allowed = {row['label']+suffix for row in plan['schedule'] for suffix in ('-draft','-final')}
        if label not in allowed:
            raise guard.Halt('Only preregistered evaluation stages allowed')
        exists = (OUT/'calls'/(label+'.request.json')).exists()
        if not exists and len(list((OUT/'calls').glob('*.request.json')))>=64:
            self.monitor.stop('Evaluation hard limit reached')
            raise guard.Halt('64 request hard limit')
        return super().single(label,system,user)


def execute(driver,runtime):
    plan = original.read(OUT/'plan.json')
    tasks = original.read(OLD/'source-pack.json')['evaluation']
    for row in plan['schedule']:
        runtime.run_task(driver,row['label'],plan['policies'][row['checkpoint']],
                         tasks[row['source']],development=False)
    original.store_new(OUT/'results-seal.json',dict(plan_sha256=original.sha(OUT/'plan.json'),
        events={p.name:original.sha(p) for p in sorted((OUT/'events').glob('*.json'))},
        request_slots=len(list((OUT/'calls').glob('*.request.json')))))


def run():
    require_resume()  # Original stopped-wave authorization never suffices here.
    # Reuse the reviewed monitor/transport; only output root and authorization are rebound.
    original.OUT = OUT
    original.require_resume = require_resume
    guard.OUT = OUT
    monitor = guard.Monitor()
    monitor.check()
    lock = OUT/'RUNNING.lock'
    with lock.open('x',encoding='utf8') as stream:
        stream.write('Separate locked-checkpoint evaluation; no automatic restart.\n')
    driver = EvaluationDriver(monitor)
    try:
        monitor.start()
        import consistent_study as runtime
        runtime.OUT = OUT
        monitor.sample('after-runtime-import')
        execute(driver,runtime)
        monitor.sample('completion')
    except BaseException as error:
        monitor.stop('Evaluation halted: '+type(error).__name__)
        raise
    finally:
        driver.close()
        monitor.close()
        lock.unlink()


if __name__=='__main__':
    result={'freeze':freeze,'preflight':preflight,'probe':probe,'run':run}[sys.argv[1]]()
    if result is not None:
        print(json.dumps(result))
