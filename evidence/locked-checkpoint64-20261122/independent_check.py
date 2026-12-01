"""Exercise the real wave entry and guarded drivers with fake transport in temp dirs."""
import ast
import io
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent
HOME=ROOT.parents[1]
sys.path.insert(0,str(HOME))
import locked_checkpoint64 as wave

def main():
    checked=wave.preflight();plan=wave.original.read(ROOT/'plan.json')
    old=wave.OLD
    old_lock=wave.original.read(old/'independent-stopped-lock.json')
    def verify_old():
        for name,digest in old_lock['files_sha256'].items(): assert wave.original.sha(old/name)==digest,name
    verify_old()
    assert plan['policies']==wave.original.read(old/'versions.json')['policies']
    pack=wave.original.read(old/'source-pack.json')['evaluation']
    expected=[]
    for i,key in enumerate(sorted(pack)):
        for cp in wave.original.CHECKPOINTS[i%4:]+wave.original.CHECKPOINTS[:i%4]:
            expected.append(dict(source=key,checkpoint=cp,label=f'wave2-{key}-{cp}'))
    assert plan['schedule']==expected
    tests=[]
    with patch.object(wave.subprocess,'Popen',side_effect=AssertionError('Real process forbidden')):
        try:wave.run()
        except (FileNotFoundError,PermissionError):pass
        else:raise AssertionError('Unapproved real run allowed')
    assert not (ROOT/'RUNNING.lock').exists()
    for mode in ('success','transport_failure','old_authorization','missing_probe','wrong_plan','unapproved_stage','hard_limit'):
        with tempfile.TemporaryDirectory(prefix='independent-wave64-') as temporary:
            out=Path(temporary)
            for sub in ('calls','events'):(out/sub).mkdir()
            (out/'plan.json').write_bytes((ROOT/'plan.json').read_bytes())
            wave.original.store_new(out/'execution-preflight.json',dict(passed=True,plan_sha256=checked['plan_sha256']))
            wave.original.store_new(out/'pi-host-preflight.json',dict(plan_sha256=checked['plan_sha256'],paid_calls=0,mock_fetches=1))
            authorization=dict(resume_paid_execution=True,batch='locked-checkpoint64-20261122',hard_limit=64,authorization_evidence='TEMPORARY TEST FIXTURE ONLY',plan_sha256=checked['plan_sha256'],pi_host_preflight_sha256=wave.original.sha(out/'pi-host-preflight.json'))
            if mode=='old_authorization':authorization=wave.original.read(old/'resume-authorization.json')
            if mode=='wrong_plan':authorization['plan_sha256']='0'*64
            wave.original.store_new(out/'resume-authorization.json',authorization)
            if mode=='missing_probe':(out/'pi-host-preflight.json').unlink()
            sent=[];labels=[];launches=[]
            class Input:
                def write(self,value):sent.append(json.loads(value))
                def flush(self):pass
                def close(self):pass
            class Output:
                def readline(self):
                    failed=mode=='transport_failure' and len(sent)==3
                    return json.dumps(dict(httpStatus=None if failed else 200,stop='error' if failed else 'stop',transportError='UND_ERR_CONNECT_TIMEOUT' if failed else None,calls=1,output='{"artifact":{"amount":1}}'))+'\n'
            class Process:
                stdin=Input();stdout=Output()
                def wait(self,timeout=None):return 0
                def kill(self):pass
            def launch(*args,**kwargs):
                assert args[0]==['node','engineering_pi.mjs'];launches.append(1);return Process()
            def stages(driver,label,policy,case):
                row=next(r for r in expected if r['label']==label)
                assert case==pack[row['source']] and policy==plan['policies'][row['checkpoint']]
                for suffix in ('-draft','-final'):
                    labels.append(label+suffix)
                    driver.single(label+suffix,policy['task'],json.dumps(case))
                return {'final':{'resolved_artifact':{'amount':1}}}
            runtime=ModuleType('consistent_study')
            tree=ast.parse((HOME/'consistent_study.py').read_text(encoding='utf8'))
            node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run_task')
            runtime.__dict__.update(OUT=out,execute_two_stage=stages,policy_id=wave.original.policy_id,store_new=wave.original.store_new)
            exec(compile(ast.Module(body=[node],type_ignores=[]),'frozen-run-task','exec'),runtime.__dict__)
            monitor_type=wave.guard.Monitor
            def make_monitor():
                return monitor_type(sampler=lambda:dict(utc=wave.guard.timestamp(),acceptable=True,available_physical_GiB=48,commit_headroom_GiB=52))
            with patch.object(wave,'OUT',out),patch.object(wave.original,'OUT',old),patch.object(wave.original,'require_resume',wave.original.require_resume),patch.object(wave.guard,'OUT',old),patch.object(wave.guard,'Monitor',make_monitor),patch.object(wave.subprocess,'Popen',launch),patch.dict(sys.modules,{'consistent_study':runtime}):
                if mode in ('unapproved_stage','hard_limit'):
                    wave.original.OUT=out;wave.guard.OUT=out;wave.original.require_resume=wave.require_resume
                    monitor=make_monitor();driver=wave.EvaluationDriver(monitor)
                    if mode=='hard_limit':
                        for i in range(64):wave.original.store_new(out/'calls'/f'occupied{i}.request.json',{})
                    try:driver.single('not-a-stage' if mode=='unapproved_stage' else expected[0]['label']+'-draft','s','u')
                    except wave.guard.Halt:pass
                    else:raise AssertionError('Stage/limit accepted')
                    assert not sent and not launches
                else:
                    failed=False
                    try:wave.run()
                    except (wave.guard.Halt,PermissionError,FileNotFoundError):failed=True
                    if mode=='success':
                        assert not failed and len(sent)==64 and len(launches)==1
                        assert labels==[r['label']+suffix for r in expected for suffix in ('-draft','-final')]
                        seal=wave.original.read(out/'results-seal.json')
                        assert seal['request_slots']==64 and len(seal['events'])==32
                        assert all('reference' not in wave.original.read(p) for p in (out/'events').glob('*.json'))
                    elif mode=='transport_failure':
                        assert failed and len(sent)==3 and (out/'STOP.json').exists() and not (out/'results-seal.json').exists()
                        assert len(list((out/'calls').glob('*.request.json')))==3
                        try:wave.run()
                        except wave.guard.Halt:pass
                        else:raise AssertionError('Persistent stop bypassed')
                        assert len(sent)==3
                    else:assert failed and not sent and not launches
                assert not (out/'RUNNING.lock').exists()
                tests.append(dict(case=mode,passed=True,simulated_dispatches=len(sent)))
        verify_old()
    assert not list((ROOT/'calls').glob('*.json')) and not list((ROOT/'events').glob('*.json'))
    assert not (ROOT/'resume-authorization.json').exists()
    report=dict(passed=True,plan_sha256=checked['plan_sha256'],tests=tests,old_locked_files_unchanged=len(old_lock['files_sha256']),real_run_and_guarded_driver_exercised=True,stage_feedback_mocked=True,model_calls=0,node_processes=0,execution_authorized=False)
    (ROOT/'independent-execution-review.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
