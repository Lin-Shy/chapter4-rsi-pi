"""Score only a sealed or stopped wave; no runtime imports, network, or inference."""
from datetime import datetime
import importlib.util
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
HOME=ROOT.parents[1]
OLD=HOME/'evidence/continuation-reset100-preparation-20261122'
sys.path[:0]=[str(HOME),str(OLD)]
spec=importlib.util.spec_from_file_location('prior_independent_audit',OLD/'independent_stopped_audit.py')
prior=importlib.util.module_from_spec(spec);spec.loader.exec_module(prior)
from scoring import assess
from audit_water import decode,policy_id
read=prior.read;sha=prior.sha

def main():
    sealed=(ROOT/'results-seal.json').exists();stopped=(ROOT/'STOP.json').exists()
    if not sealed and not stopped:raise RuntimeError('Await seal or STOP; no interim scoring')
    if (ROOT/'RUNNING.lock').exists():raise RuntimeError('Wait for process cleanup before audit')
    plan=read(ROOT/'plan.json');pack=read(OLD/'source-pack.json')['evaluation']
    for name,digest in plan['bindings'].items():assert sha(HOME/name)==digest,name
    oldlock=read(OLD/'independent-stopped-lock.json')
    for name,digest in oldlock['files_sha256'].items():assert sha(OLD/name)==digest,name
    authorization=read(ROOT/'resume-authorization.json')
    assert authorization['plan_sha256']==sha(ROOT/'plan.json') and authorization['hard_limit']==64
    assert authorization['pi_host_preflight_sha256']==sha(ROOT/'pi-host-preflight.json')
    assert read(ROOT/'execution-preflight.json')['plan_sha256']==sha(ROOT/'plan.json')
    assert plan['policies']==read(OLD/'versions.json')['policies']
    scope={'evaluate':prior.evaluate,'json':json,'math':math}
    prior.frozen_parts('engineering_calc.py',{'GUIDE','materialize'},scope)
    prior.frozen_parts('execution_feedback_v2.py',{'execution_feedback'},scope)
    scope['calculator_feedback']=scope['execution_feedback']
    prior.frozen_parts('execution_feedback_v3.py',{'SCHEMA','execution_feedback'},scope)
    requests={p.name.removesuffix('.request.json'):read(p) for p in (ROOT/'calls').glob('*.request.json')}
    responses={p.name.removesuffix('.response.json'):read(p) for p in (ROOT/'calls').glob('*.response.json')}
    events={p.stem:read(p) for p in (ROOT/'events').glob('*.json')}
    if sealed:
        seal=read(ROOT/'results-seal.json')
        assert seal['plan_sha256']==sha(ROOT/'plan.json') and seal['request_slots']==64
        assert len(seal['events'])==32
        for name,digest in seal['events'].items():assert sha(ROOT/'events'/name)==digest
    expected=[];positions=[];checked=[]
    for row in plan['schedule']:
        case=pack[row['source']];policy=plan['policies'][row['checkpoint']];label=row['label']
        expected.extend([label+'-draft',label+'-final'])
        for stage in ('draft','final'):
            key=label+'-'+stage
            if key not in requests:continue
            if stage=='draft':
                user=case['contract']+'\nTask settings: '+json.dumps(case['settings'])+'\n'+scope['GUIDE']+'\n'+scope['SCHEMA']+'\n'+json.dumps(case['files'])
            else:
                assert label in events,'Final without completed event requires separate failure audit'
                user=('Review the actual calculator results and internal consistency issues using original files. Return exactly one JSON object with artifact and optional witnesses; no prose or Markdown. '+scope['SCHEMA']+'\n'+scope['GUIDE']+'\n'+json.dumps(dict(execution=events[label]['trace']['draft'],files=case['files'])))
            assert requests[key]==dict(system=policy['task'],user=user),key
            if key in responses:
                response=responses[key]
                assert response['sent']==dict(model='deepseek-v4.1-flash',messages=[dict(role='system',content=policy['task']),dict(role='user',content=user)],max_tokens=1200,temperature=0,thinking={'type':'disabled'}),key
                if label in events:
                    assert prior.equal(scope['execution_feedback'](case,decode(response['output'])),events[label]['trace'][stage]),key
            checked.append(key)
        event=events.get(label)
        if event:
            assert event['policy']==policy_id(policy) and 'reference' not in event and 'fields' not in event
            assert prior.equal(event['artifact'],event['trace']['final']['resolved_artifact'])
        fields=assess(case,event['artifact'] if event else None)
        positions.append(dict(source=row['source'],checkpoint=row['checkpoint'],status='completed' if event else 'attempted_failed' if label+'-draft' in requests else 'not_run',fields=fields,success=all(fields.values())))
    assert set(checked)==set(requests) and len(requests)<=64
    monitor=[json.loads(x) for x in (ROOT/'host-monitor.jsonl').read_text().splitlines()]
    before=[x['phase'].split(':',1)[1] for x in monitor if x['phase'].startswith('before-request:')]
    after=[x['phase'].split(':',1)[1] for x in monitor if x['phase'].startswith('after-request:')]
    assert before==expected[:len(requests)] and set(before)==set(requests)
    assert after==before
    if stopped:
        stop=read(ROOT/'STOP.json')
        assert stop['request_slots']==len(requests) and not stop['automatic_restart_allowed']
    if sealed:assert after==before and not stopped and len(requests)==len(responses)==64 and len(events)==32
    periodic=[datetime.fromisoformat(x['utc']) for x in monitor if x['phase']=='periodic']
    gaps=[(b-a).total_seconds() for a,b in zip(periodic,periodic[1:])]
    failed=[k for k,v in responses.items() if v.get('httpStatus')!=200 or v.get('stop')=='error' or v.get('transportError') or v.get('hostError')]
    assert len({v['session'] for v in responses.values()})==len(responses)
    assert all(v['calls']==1 for v in responses.values())
    usage={k:sum(v['usage'][k] for v in responses.values() if v.get('usage')) for k in ('input','output','cacheRead','cacheWrite')}
    usage['reported_total']=sum(usage.values())
    summaries={cp:dict(denominator=8,completed=sum(p['status']=='completed' for p in positions if p['checkpoint']==cp),success=sum(p['success'] for p in positions if p['checkpoint']==cp),fields={f:sum(p['fields'][f] for p in positions if p['checkpoint']==cp) for f in ('amount','decision','evidence')}) for cp in plan['policies']}
    paired={}
    for key in sorted(pack):
        rows={p['checkpoint']:p for p in positions if p['source']==key}
        values={arm:(int(rows[arm+'-candidate']['success'])-int(rows[arm+'-parent']['success']) if all(rows[arm+'-'+c]['status']=='completed' for c in ('parent','candidate')) else None) for arm in ('carry','reset')}
        paired[key]={**values,'difference_in_differences':values['carry']-values['reset'] if None not in values.values() else None}
    totals={arm:sum(v[arm] for v in paired.values()) if all(v[arm] is not None for v in paired.values()) else None for arm in ('carry','reset','difference_in_differences')}
    old_result=read(OLD/'independent-stopped-results.json')
    report=dict(audit_passed=True,experiment_completed=sealed and not stopped,plan_sha256=sha(ROOT/'plan.json'),positions=positions,checkpoint_summary=summaries,paired_source_changes=paired,net_change_counts=totals,source_denominator=8,request_slots=len(requests),successful_responses=len(responses)-len(failed),failed_requests=failed,unknown_usage_requests=failed+[k for k in requests if k not in responses],usage=usage,response_ms_sum=sum(v['ms'] for v in responses.values()),old_wave=dict(request_slots=25,reported_usage=old_result['usage'],unknown_usage_requests=old_result['unknown_usage_requests']),cumulative_request_slots=25+len(requests),monitor=dict(samples=len(monitor),periodic_samples=len(periodic),maximum_periodic_gap_seconds=max(gaps) if gaps else None,minimum_physical_GiB=min(x['available_physical_GiB'] for x in monitor),minimum_commit_headroom_GiB=min(x['commit_headroom_GiB'] for x in monitor),all_acceptable=all(x['acceptable'] for x in monitor),before_requests=len(before),after_requests=len(after),stderr_empty=not (ROOT/'node-stderr.log').read_bytes(),stop_present=stopped),old_locked_files_unchanged=len(oldlock['files_sha256']),source_exposure={'T01':'previously dispatched in stopped wave; remeasured here','T02-T08':'not dispatched in old wave; dispatched here only when corresponding request exists'},interpretation='Eight sources, four fixed checkpoints; candidates remain rejected. No additional independent learning trajectory or deployment gain demonstrated.',model_calls_by_auditor=0,local_solver_calls=0)
    report['coverage']={status:sum(p['status']==status for p in positions) for status in ('completed','attempted_failed','not_run')}
    report['coverage']['planned']=32
    report['failed_response_details']={key:{field:responses[key].get(field) for field in ('stop','transportError','hostError','httpStatus','calls','ms','usage')} for key in failed}
    report['source_exposure']={key:{'previously_dispatched':key=='T01','new_wave_dispatched':any(row['source']==key and row['label']+'-draft' in requests for row in plan['schedule'])} for key in sorted(pack)}
    (ROOT/'independent-results.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    files=list((ROOT/'calls').glob('*.json'))+list((ROOT/'events').glob('*.json'))+[p for p in ROOT.glob('*') if p.is_file() and p.name not in ('independent-results-lock.json','independent-result-review.json')]
    lock={'files_sha256':{p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(files))}}
    (ROOT/'independent-results-lock.json').write_text(json.dumps(lock,indent=2),encoding='utf8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('positions','paired_source_changes')},indent=2))

if __name__=='__main__':main()
