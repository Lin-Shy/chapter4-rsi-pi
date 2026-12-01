"""Offline invariance checks for the unrun reported-direction successor."""
import copy
import json
from pathlib import Path
from feedback_compare import HOME,OUT,read,sha
from audit_water import decode
from execution_feedback_candidate import execution_feedback as conservative
from execution_feedback_direction import execution_feedback,execute_two_stage


def main():
    tasks=read(OUT/'public/tasks.json')
    rows=[]
    for key,case in sorted(tasks.items()):
        for slot in ('draft','old1','old2','new1','new2'):
            path=OUT/'calls'/(key+'-'+slot+'.response.json')
            raw=decode(read(path)['output']); before=copy.deepcopy(raw)
            baseline=conservative(case,raw); current=execution_feedback(case,raw)
            assert raw==before
            for field in ('resolved_artifact','decision_analysis','internal_consistency_issues',
                          'required_field_issues','optional_witness_issues','calculator_errors'):
                assert current[field]==baseline[field]
            rows.append(dict(source=key,slot=slot,comparison=current['reported_comparison'],
                             decision_analysis=current['decision_analysis'],response_sha256=sha(path)))
    for key in ('T05','T10'):
        row=next(r for r in rows if r['source']==key and r['slot']=='draft')
        assert row['comparison']['relation']=='above'
        assert row['decision_analysis']['status']=='ambiguous'
    case=read(HOME/'evidence/improver100-20261122/improver-public/tasks.json')['T01']
    raw={'artifact':dict(amount=2.170000005,decision='release',evidence=['balance.csv'])}
    feedback=execution_feedback(case,raw)
    assert feedback['reported_comparison']['relation']=='above'
    assert feedback['decision_analysis']['status']=='ambiguous'
    assert feedback['resolved_artifact']==raw['artifact']
    class Mock:
        def __init__(self):self.calls=[]
        def single(self,label,system,user):
            self.calls.append((label,system,user));return copy.deepcopy(raw)
    driver=Mock();trace=execute_two_stage(driver,'mock',{'task':'fixed'},case)
    assert len(driver.calls)==2 and all(c[1]=='fixed' for c in driver.calls)
    sent=json.loads(driver.calls[1][2].split('\n')[-1])
    assert sent['execution']==trace['draft'] and sent['files']==case['files']
    assert trace['final']['resolved_artifact']==raw['artifact']
    dest=HOME/'evidence/feedback-direction-20261122';dest.mkdir(exist_ok=True)
    result=dict(model_calls=0,model_efficacy_tested=False,production_enabled=False,
        observed_artifacts=50,physical_sources=10,source_status='post-hoc exposed',rows=rows,
        counterexample_preserved=True,mock_two_stage_passed=True,
        source_hashes={n:sha(HOME/n) for n in ('execution_feedback_direction.py',
          'execution_feedback_candidate.py','check_feedback_direction.py')},
        parent_plan_sha256=sha(OUT/'plan.json'))
    (dest/'checks.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('50 frozen artifacts unchanged; ambiguity retained; reported direction and counterexample verified; two-stage mock passed.')


if __name__=='__main__':main()
