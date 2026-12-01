"""Audit the stopped batch without executing its runtime or sending requests."""
import ast
import csv
from datetime import datetime
import hashlib
import io
import json
import math
import operator
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
HOME=ROOT.parents[1]
sys.path.insert(0,str(HOME))
from audit_water import decode, policy_id
from scoring import assess, reference

def read(p): return json.loads(p.read_bytes())
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def equal(a,b):
    if type(a) in (int,float) and type(b) in (int,float): return math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-10)
    if isinstance(a,dict) and isinstance(b,dict): return a.keys()==b.keys() and all(equal(a[k],b[k]) for k in a)
    if isinstance(a,list) and isinstance(b,list): return len(a)==len(b) and all(equal(x,y) for x,y in zip(a,b))
    return a==b

def evaluate(expression, files):
    assert expression.startswith('=')
    def apply(fn,a,b):
        if isinstance(a,list) or isinstance(b,list):
            n=len(a) if isinstance(a,list) else len(b)
            if isinstance(a,list) and isinstance(b,list): assert len(a)==len(b)
            return [apply(fn,a[i] if isinstance(a,list) else a,b[i] if isinstance(b,list) else b) for i in range(n)]
        return fn(a,b)
    def visit(n):
        if isinstance(n,ast.Constant): return n.value
        if isinstance(n,ast.List): return [visit(v) for v in n.elts]
        if isinstance(n,ast.UnaryOp): return apply(operator.mul,-1 if isinstance(n.op,ast.USub) else 1,visit(n.operand))
        if isinstance(n,ast.BinOp): return apply({ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}[type(n.op)],visit(n.left),visit(n.right))
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name):
            args=[visit(v) for v in n.args]
            if n.func.id=='col':
                filename,column,*where=args
                return [float(r[column]) for r in csv.DictReader(io.StringIO(files[filename])) if not where or r[where[0]]==str(where[1])]
            if n.func.id=='trapz':
                y,x=args
                assert len(y)==len(x)
                return sum((x[i+1]-x[i])*(y[i]+y[i+1])/2 for i in range(len(x)-1))
            return {'first':lambda x:x[0],'last':lambda x:x[-1],'total':sum,'mean':lambda x:sum(x)/len(x),'low':min,'high':max,'abs':abs,'sqrt':math.sqrt,'round':round}[n.func.id](*args)
        raise ValueError('Unsupported audited expression')
    value=visit(ast.parse(expression[1:],mode='eval').body)
    assert type(value) in (int,float) and math.isfinite(value)
    return float(value)

def frozen_parts(name, selected, scope):
    tree=ast.parse((ROOT/'source'/name).read_text(encoding='utf8'))
    nodes=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and n.name in selected) or (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in selected for t in n.targets))]
    exec(compile(ast.Module(body=nodes,type_ignores=[]),name,'exec'),scope)

def main():
    assert (ROOT/'STOP.json').exists() and not (ROOT/'RUNNING.lock').exists()
    assert not (ROOT/'results-seal.json').exists()
    plan=read(ROOT/'plan.json');pack=read(ROOT/'source-pack.json');versions=read(ROOT/'versions.json')
    for name,digest in plan['bindings'].items(): assert sha(HOME/name)==digest,name
    manifest=read(ROOT/'resume-manifest.json');authorization=read(ROOT/'resume-authorization.json')
    for name,digest in manifest['bindings'].items(): assert sha(HOME/name)==digest
    assert authorization['resume_manifest_sha256']==sha(ROOT/'resume-manifest.json')
    assert authorization['independent_guard_review_sha256']==sha(ROOT/'guard-independent-review.json')
    scope={'evaluate':evaluate,'json':json,'math':math}
    frozen_parts('engineering_calc.py',{'GUIDE','materialize'},scope)
    frozen_parts('execution_feedback_v2.py',{'execution_feedback'},scope)
    scope['calculator_feedback']=scope['execution_feedback']
    frozen_parts('execution_feedback_v3.py',{'SCHEMA','execution_feedback'},scope)
    feedback=scope['execution_feedback'];guide=scope['GUIDE'];schema=scope['SCHEMA']
    requests={p.name.removesuffix('.request.json'):read(p) for p in (ROOT/'calls').glob('*.request.json')}
    responses={p.name.removesuffix('.response.json'):read(p) for p in (ROOT/'calls').glob('*.response.json')}
    assert requests.keys()==responses.keys()
    events={p.stem:read(p) for p in (ROOT/'events').glob('*.json')}
    expected=[];checked=[];decisions={}
    def verify(label,system,user):
        expected.append(label)
        if label not in requests: return
        assert requests[label]==dict(system=system,user=user),label
        response=responses[label];sent=response['sent']
        assert sent=={'model':'deepseek-v4.1-flash','messages':[{'role':'system','content':system},{'role':'user','content':user}],'max_tokens':1200,'temperature':0,'thinking':{'type':'disabled'}},label
        checked.append(label)
    def task(label,policy,case):
        initial=case['contract']+'\nTask settings: '+json.dumps(case['settings'])+'\n'+guide+'\n'+schema+'\n'+json.dumps(case['files'])
        verify(label+'-draft',policy['task'],initial)
        if label not in events: return
        event=events[label];assert event['policy']==policy_id(policy)
        for stage in ('draft','final'):
            raw=decode(responses[label+'-'+stage]['output'])
            assert equal(feedback(case,raw),event['trace'][stage]),label+'-'+stage
        prompt=('Review the actual calculator results and internal consistency issues using original files. Return exactly one JSON object with artifact and optional witnesses; no prose or Markdown. '+schema+'\n'+guide+'\n'+json.dumps(dict(execution=event['trace']['draft'],files=case['files'])))
        verify(label+'-final',policy['task'],prompt)
        assert equal(event['artifact'],event['trace']['final']['resolved_artifact'])
        if not label.startswith('T'):
            assert equal(event['reference'],reference(case)[0])
            assert event['fields']==assess(case,event['artifact'])
            assert event['success']==all(event['fields'].values())
        else: assert 'reference' not in event and 'fields' not in event
    for arm in ('carry','reset'):
        parent=plan['policies'][arm];case=pack['development']['D01']
        task(arm+'-current',parent,case)
        prompt=('Propose a persistent JSON patch containing only task (nonempty <=1100 UTF-8 bytes), or abstain. This instruction is reused for weighing and flow tasks in a fixed two-stage execution loop: draft, calculator feedback, final artifact. Improve complete delivery while retaining prior abilities. Source rules and improve remain fixed.\n'+json.dumps(dict(policy=parent,case=case,execution=events[arm+'-current'])))
        verify(arm+'-proposal',parent['improve'],prompt)
        patch=decode(responses[arm+'-proposal']['output'])
        assert set(patch)=={'task'} and isinstance(patch['task'],str) and 0<len(patch['task'].encode())<=1100
        candidate={**parent,**patch};decision=events[arm+'-decision']
        assert decision['candidate']==candidate and decision['parent']==parent and decision['patch']==patch and decision['issues']==[]
        for index,gate in enumerate(plan['gates']):
            assert gate==list(pack['gates'].values())[index]
            for kind,policy in [('parent',parent),('candidate',candidate)]:task(f'{arm}-gate{index}-{kind}',policy,gate)
        pairs=[{kind:events[f'{arm}-gate{i}-{kind}'] for kind in ('parent','candidate')} for i in range(2)]
        retain=all(not v or p['candidate']['fields'][k] for p in pairs for k,v in p['parent']['fields'].items())
        gain=any(p['candidate']['success'] and not p['parent']['success'] for p in pairs)
        accepted=bool(candidate!=parent and retain and gain)
        assert (decision['retained'],decision['gain'],decision['accepted'])==(retain,gain,accepted)
        assert decision['next_policy']==(candidate if accepted else parent)
        assert versions['policies'][arm+'-parent']==parent and versions['policies'][arm+'-candidate']==candidate
        decisions[arm]={'retained':retain,'gain':gain,'accepted':accepted,'parent_gate_successes':sum(p['parent']['success'] for p in pairs),'candidate_gate_successes':sum(p['candidate']['success'] for p in pairs),'next_policy_id':policy_id(decision['next_policy'])}
    checkpoints=('carry-parent','reset-parent','carry-candidate','reset-candidate')
    positions=[]
    for i,(key,case) in enumerate(sorted(pack['evaluation'].items())):
        for cp in checkpoints[i%4:]+checkpoints[:i%4]:
            label=key+'-'+cp;task(label,versions['policies'][cp],case)
            status='completed' if label in events else 'attempted_failed' if label+'-draft' in requests else 'not_run'
            fields=assess(case,events[label]['artifact']) if label in events else {k:False for k in ('amount','decision','evidence')}
            positions.append({'source':key,'checkpoint':cp,'status':status,'fields':fields,'success':all(fields.values())})
    assert set(checked)==set(requests) and len(checked)==len(requests)
    assert all(versions['ids'][cp]==policy_id(versions['policies'][cp]) for cp in checkpoints)
    monitor=[json.loads(x) for x in (ROOT/'host-monitor.jsonl').read_text().splitlines()]
    before=[x['phase'].split(':',1)[1] for x in monitor if x['phase'].startswith('before-request:')]
    after=[x['phase'].split(':',1)[1] for x in monitor if x['phase'].startswith('after-request:')]
    assert before==after==expected[:len(requests)] and set(before)==set(requests)
    assert all(x['acceptable'] and x['available_physical_GiB']>=16 and x['commit_headroom_GiB']>=16 for x in monitor)
    times=[datetime.fromisoformat(x['utc']) for x in monitor if x['phase']=='periodic']
    gaps=[(b-a).total_seconds() for a,b in zip(times,times[1:])]
    stop=read(ROOT/'STOP.json');assert stop['request_slots']==len(requests) and not stop['automatic_restart_allowed']
    failures=[k for k,v in responses.items() if v.get('stop')=='error' or v.get('httpStatus')!=200]
    assert failures==['T01-reset-parent-draft']
    assert responses[failures[0]]['transportError']=='UND_ERR_CONNECT_TIMEOUT'
    assert not (ROOT/'node-stderr.log').read_bytes()
    assert len({v['session'] for v in responses.values()})==len(responses)
    assert all(v['calls']==1 for v in responses.values())
    totals={k:sum(v['usage'][k] for v in responses.values() if v.get('usage')) for k in ('input','output','cacheRead','cacheWrite')}
    totals['reported_total']=sum(totals.values())
    summary={cp:{'denominator':8,'completed':sum(p['status']=='completed' for p in positions if p['checkpoint']==cp),'success':sum(p['success'] for p in positions if p['checkpoint']==cp),'fields':{k:sum(p['fields'][k] for p in positions if p['checkpoint']==cp) for k in ('amount','decision','evidence')}} for cp in checkpoints}
    report={'audit_passed':True,'experiment_completed':False,'stop':stop,'request_slots':len(requests),'successful_responses':len(responses)-len(failures),'failed_requests':failures,'unknown_usage_requests':failures,'usage':totals,'elapsed_response_ms_sum':sum(v['ms'] for v in responses.values()),'decisions':decisions,'positions':positions,'checkpoint_accounting':summary,'paired_source_increments':None,'difference_in_differences':None,'paired_effect_not_estimable_reason':'Only one of 32 positions completed; no source has both parent and candidate deliveries in either arm. Missing positions are retained in full denominators, not interpreted as version effects.','monitor_samples':len(monitor),'periodic_samples':len(times),'maximum_periodic_gap_seconds':max(gaps),'minimum_physical_GiB':min(v['available_physical_GiB'] for v in monitor),'minimum_commit_headroom_GiB':min(v['commit_headroom_GiB'] for v in monitor),'request_prompts_and_sent_verified':len(checked),'no_request_after_stop_observed':True,'reported_zero_failure_usage_not_assumed_actual_zero':True,'auditor_model_calls':0,'auditor_solver_calls':0}
    report['coverage']={'planned':32,'completed':1,'attempted_failed':1,'not_run':30,'distinct_planned_sources':8,'distinct_sources_with_any_dispatch':1,'distinct_sources_with_complete_four_checkpoints':0}
    report['per_source_paired_effects']={key:{'carry_candidate_minus_parent':None,'reset_candidate_minus_parent':None,'difference_in_differences':None,'reason':'incomplete paired observations'} for key in sorted(pack['evaluation'])}
    exposure={'frozen_provenance_modified':False,'development':{'D01':'dispatched in both arms'},'gates':{'G01':'previously exposed original gate reused','G02':'previously exposed original gate reused'},'evaluation':{key:('dispatched; failed transmission conservatively counts as exposure' if key=='T01' else 'not dispatched') for key in sorted(pack['evaluation'])},'limitation':'Does not claim all eight new sources were model evaluated.'}
    (ROOT/'independent-runtime-exposure.json').write_text(json.dumps(exposure,indent=2),encoding='utf8')
    (ROOT/'independent-stopped-results.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    files=list((ROOT/'calls').glob('*.json'))+list((ROOT/'events').glob('*.json'))+[ROOT/name for name in ['plan.json','source-pack.json','versions.json','STOP.json','host-monitor.jsonl','node-stderr.log','resume-authorization.json','resume-manifest.json','guard-independent-review.json','independent-stopped-results.json','independent-runtime-exposure.json','independent_stopped_audit.py']]
    lock={'status':'stopped, not a completed result seal','files_sha256':{p.relative_to(ROOT).as_posix():sha(p) for p in sorted(files)}}
    (ROOT/'independent-stopped-lock.json').write_text(json.dumps(lock,indent=2),encoding='utf8')
    print(json.dumps({k:v for k,v in report.items() if k!='positions'},indent=2))

if __name__=='__main__':main()
