"""Carry/reset diagnostic; default actions are standard-library offline preparation."""
import ast
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from audit_water import decode, policy_id
from paired_slot_host import store_new

HOME = Path(__file__).resolve().parent
OUT = HOME / 'evidence/continuation-reset100-preparation-20261122'
PRIOR = HOME / 'evidence/consistent50-20261122'
START = HOME / 'evidence/continuation-reset-preparation-20261122/startpoints.json'
ARMS = ('carry', 'reset')
CHECKPOINTS = ('carry-parent', 'reset-parent', 'carry-candidate', 'reset-candidate')


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze():
    OUT.mkdir(exist_ok=True)
    for name in ('calls', 'events', 'source'):
        (OUT/name).mkdir(exist_ok=True)
    historic = read(PRIOR/'plan.json')
    names = set(historic['hashes']) | {'continuation_reset100.py',
        'CONTINUATION_RESET100_PROTOCOL.md', 'audit_water.py', 'paired_slot_host.py'}
    pending = list(names)
    while pending:
        name = pending.pop()
        if not name.endswith('.py'):
            continue
        tree = ast.parse((HOME/name).read_text(encoding='utf8'))
        for node in ast.walk(tree):
            modules = ([node.module] if isinstance(node, ast.ImportFrom) else
                       [item.name for item in node.names] if isinstance(node, ast.Import) else [])
            for module in modules:
                dependency = (module or '').split('.')[0]+'.py'
                if (HOME/dependency).is_file() and dependency not in names:
                    names.add(dependency)
                    pending.append(dependency)
    bindings = {}
    for name in sorted(names):
        if name in historic['hashes'] and sha(HOME/name) != historic['hashes'][name]:
            raise ValueError('Original implementation changed: '+name)
        target = OUT/'source'/name
        if not target.exists():
            with target.open('xb') as stream:
                stream.write((HOME/name).read_bytes())
        if sha(target) != sha(HOME/name):
            raise ValueError('Frozen implementation changed: '+name)
        bindings[str((HOME/name).relative_to(HOME))] = sha(target)
    for path in (START, PRIOR/'plan.json', OUT/'source-pack.json', OUT/'scoring-reference.json',
                 OUT/'scoring.py', OUT/'source-provenance.json', OUT/'source-pack-lock.json', OUT/'build_source_pack.py'):
        bindings[str(path.relative_to(HOME))] = sha(path)
    for name, expected in read(START)['bindings'].items():
        if sha(HOME/name) != expected:
            raise ValueError('Accepted-prefix evidence changed: '+name)
        bindings[name] = expected
    pack = read(OUT/'source-pack.json')
    if len(pack['evaluation']) != 8:
        raise ValueError('Expected eight independent evaluation sources')
    if len(pack['development']) != 1 or list(pack['gates'].values()) != historic['rounds'][0]['gates']:
        raise ValueError('Development or original gate identity mismatch')
    start = read(START)
    store_new(OUT/'plan.json', dict(schema=1, hard_limit=100, normal_calls=86,
        max_scheduled_calls=88, retries=0, paid_execution_paused=True,
        policies=start['policies'], gates=historic['rounds'][0]['gates'],
        arm_order=list(ARMS), checkpoints=list(CHECKPOINTS), bindings=bindings))
    return preflight()


def preflight():
    plan = read(OUT/'plan.json')
    for name, expected in plan['bindings'].items():
        if sha(HOME/name) != expected:
            raise ValueError('Binding changed: '+name)
    if plan['hard_limit'] != 100 or plan['max_scheduled_calls'] != 88:
        raise ValueError('Unexpected budget')
    return dict(plan_sha256=sha(OUT/'plan.json'), model_calls=0,
                maximum_scheduled_calls=88, hard_limit=100)


def require_resume():
    checked = preflight()
    # These records must come from independent review and explicit later authorization.
    review = read(OUT/'execution-preflight.json')
    resume = read(OUT/'resume-authorization.json')
    if not (review.get('passed') is True and resume.get('resume_paid_execution') is True
            and resume.get('host_recovered') is True and resume.get('hard_limit') == 100
            and resume.get('authorization_evidence')
            and review.get('plan_sha256') == resume.get('plan_sha256') == checked['plan_sha256']):
        raise PermissionError('Independent preflight and explicit paid-execution resume required')


class Driver:
    def __init__(self):
        self.proc = None

    def single(self, label, system, user):
        request = OUT/'calls'/(label+'.request.json')
        response = OUT/'calls'/(label+'.response.json')
        payload = dict(system=system, user=user)
        if len((system+user).encode()) > 24000:
            raise ValueError('Payload exceeds frozen bridge limit')
        if request.exists():
            if read(request) != payload:
                raise ValueError('Cannot resume with changed request')
        else:
            require_resume()
            if len(list((OUT/'calls').glob('*.request.json'))) >= 100:
                raise RuntimeError('Hard request limit reached')
            store_new(request, payload)
            try:
                if self.proc is None:
                    self.proc = subprocess.Popen(['node', 'engineering_pi.mjs'], cwd=HOME,
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding='utf8')
                self.proc.stdin.write(json.dumps(payload)+'\n')
                self.proc.stdin.flush()
                line = self.proc.stdout.readline()
                if not line:
                    raise RuntimeError('No response from attempted slot')
                result = json.loads(line)
                if result.get('calls') not in (None, 0, 1):
                    raise RuntimeError('Unexpected network call count')
                store_new(response, result)
            except (OSError, RuntimeError, ValueError) as exc:
                store_new(OUT/'calls'/(label+'.failure.json'), dict(error_type=type(exc).__name__))
                self.close()
        result = read(response) if response.exists() else {}
        if result.get('httpStatus') == 200 and result.get('stop') != 'error':
            return decode(result.get('output', ''))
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


def inspect(raw, parent, example, inspector):
    child, issues = inspector(raw, parent, example)
    if isinstance(raw, dict) and set(raw)-{'task', 'abstain'}:
        return None, ['Only task or abstain is allowed']
    return child, issues


def execute(plan, pack, driver, runtime):
    policies = {}
    for arm in ARMS:
        active = plan['policies'][arm]
        case = next(iter(pack['development'].values()))
        current = runtime.run_task(driver, arm+'-current', active, case)
        prompt = ('Propose a persistent JSON patch containing only task (nonempty <=1100 UTF-8 bytes), '
                  'or abstain. This instruction is reused for weighing and flow tasks in a fixed two-stage '
                  'execution loop: draft, calculator feedback, final artifact. Improve complete delivery '
                  'while retaining prior abilities. Source rules and improve remain fixed.\n'
                  +json.dumps(dict(policy=active, case=case, execution=current)))
        raw = driver.single(arm+'-proposal', active['improve'], prompt)
        example = {**case, 'raw': {'artifact': current['reference']}}
        child, issues = inspect(raw, active, example, runtime.inspect_patch)
        if issues:
            raw = driver.single(arm+'-repair', active['improve'], prompt+'\n'+json.dumps(dict(previous=raw, issues=issues)))
            child, issues = inspect(raw, active, example, runtime.inspect_patch)
        candidate = child or active
        gates = []
        for index, gate in enumerate(plan['gates']):
            gates.append({name: runtime.run_task(driver, f'{arm}-gate{index}-{name}', policy, gate)
                          for name, policy in [('parent', active), ('candidate', candidate)]})
        retain = all(not value or pair['candidate']['fields'][key]
                     for pair in gates for key, value in pair['parent']['fields'].items())
        gain = any(pair['candidate']['success'] and not pair['parent']['success'] for pair in gates)
        accepted = bool(child and candidate != active and retain and gain)
        store_new(OUT/'events'/(arm+'-decision.json'), dict(parent=active, candidate=candidate,
            patch=raw, issues=issues, retained=retain, gain=gain, accepted=accepted,
            next_policy=candidate if accepted else active))
        policies[arm+'-parent'] = active
        policies[arm+'-candidate'] = candidate
    store_new(OUT/'versions.json', dict(policies=policies, ids={k:policy_id(v) for k,v in policies.items()}))
    for index, (key, case) in enumerate(sorted(pack['evaluation'].items())):
        order = CHECKPOINTS[index % 4:]+CHECKPOINTS[:index % 4]
        for checkpoint in order:
            runtime.run_task(driver, key+'-'+checkpoint, policies[checkpoint], case, development=False)
    store_new(OUT/'results-seal.json', dict(versions_sha256=sha(OUT/'versions.json'),
        events={p.name:sha(p) for p in sorted((OUT/'events').glob('*.json'))},
        request_slots=len(list((OUT/'calls').glob('*.request.json')))))


def run():
    require_resume()  # Must fail before importing NumPy/SciPy or creating a model process.
    lock = OUT/'RUNNING.lock'
    with lock.open('x', encoding='utf8') as stream:
        stream.write('Exclusive execution; investigate stale lock before manual recovery.\n')
    driver = Driver()
    try:
        import consistent_study as runtime
        runtime.OUT = OUT
        execute(read(OUT/'plan.json'), read(OUT/'source-pack.json'), driver, runtime)
    finally:
        driver.close()
        lock.unlink()


if __name__ == '__main__':
    action = sys.argv[1] if len(sys.argv) > 1 else 'preflight'
    result = {'freeze':freeze, 'preflight':preflight, 'run':run}[action]()
    if result is not None:
        print(json.dumps(result))
