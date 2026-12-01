"""Pre-outcome controlled fixtures, with sealed labels and exact independent checks."""
import copy
import csv
from decimal import Decimal
from fractions import Fraction
import io
from pathlib import Path
import shutil
import sys

HERE=Path(__file__).resolve().parent
PI=HERE.parents[2]
sys.path.insert(0,str(PI/'benchmarks/feedback_compare_20261122/custodian'))
from oracle import canon,digest,read,put,reference,assess,points,vault,win32crypt
sys.path.insert(0,str(PI))
from execution_feedback_candidate import execution_feedback as conservative
from execution_feedback_direction import execution_feedback as direction


def signature(c):
    if 'meter.csv' in c['files']:
        return ('flow',tuple(sorted(points(c))))
    rows=csv.DictReader(io.StringIO(c['files']['balance.csv']))
    return ('mass',tuple(sorted((r['item'],Decimal(r['grams'])) for r in rows)))


def main():
    pack=HERE.parent
    assert not (pack/'READY.json').exists()
    prior=vault()['public']['tasks']
    templates={family:next(c for c in prior.values() if filename in c['files'])
               for family,filename in [('mass','balance.csv'),('flow','meter.csv')]}
    candidates=[]
    for family in ('mass','flow'):
        for i in range(6):
            c=copy.deepcopy(templates[family])
            if family=='mass':
                amount=Decimal('6.237')+Decimal('.413')*i
                density=Decimal('1.017')+Decimal('.003')*(i%3)
                tare=Decimal(2137+173*i)
                rows=[('tare',tare),('loaded',tare+1000*density*amount)]
                if i%2:rows.reverse()
                c['files']={'balance.csv':'item,grams\n'+''.join(f'{a},{b}\n' for a,b in rows)}
                c['settings']={'density_kg_L':float(density)}
            else:
                times=[0,2+i%2,7+i,12+2*i]
                rates=[Decimal(17+3*i)/10,Decimal(31+2*i)/10,Decimal(13+i)/10,Decimal(27+4*i)/10]
                amount=sum(Decimal(b-a)*(u+v)/2 for a,b,u,v in zip(times,times[1:],rates,rates[1:]))
                unit='L/min' if i%2==0 else 'L/s';scale=60 if unit=='L/min' else 1
                rows=[f'B,{t},{r*scale},{unit}' for t,r in zip(times,rates)]
                rows.insert(2,f'A,0,{(9+i)*scale},{unit}')
                rows=rows[1:]+rows[:1] if i%2 else list(reversed(rows))
                c['files']={'meter.csv':'run,time_s,flow,unit\n'+'\n'.join(rows)+'\n'}
                c['settings']={'run':'B','window_s':[0,times[-1]],'max_gap_s':max(b-a for a,b in zip(times,times[1:])), 'requested_unit':'L'}
            sign=(1 if i%2==0 else -1)*(1 if family=='mass' else -1)
            seed_correct=i>=3
            eps=Decimal('0.000000003')
            capacity=amount+(sign*eps if seed_correct else -sign*eps)
            reported=amount+(2*sign*eps if seed_correct else Decimal(0))
            c['settings']['capacity_L']=float(capacity)
            raw={'artifact':{'amount':float(reported),'decision':'release' if sign>0 else 'hold','evidence':list(c['files'])}}
            truth,decision=reference(c)
            assert Fraction(amount)==truth
            assert Fraction(str(c['settings']['capacity_L']))==Fraction(capacity)
            fields=assess(c,raw['artifact'])
            assert fields==dict(amount=True,decision=seed_correct,evidence=True)
            baseline=conservative(c,raw);new=direction(c,raw)
            assert baseline['decision_analysis']['status']==new['decision_analysis']['status']=='ambiguous'
            assert baseline['resolved_artifact']==new['resolved_artifact']==raw['artifact']
            assert not baseline['required_field_issues'] and not baseline['optional_witness_issues'] and not baseline['calculator_errors']
            delta=Fraction.from_float(raw['artifact']['amount'])-Fraction(capacity)
            assert (delta>0)==(sign>0)
            assert (Decimal.from_float(raw['artifact']['amount'])-capacity>0)==(sign>0)
            assert abs(Fraction.from_float(raw['artifact']['amount'])-truth)<Fraction(1,10**8)
            candidates.append((digest(canon(c['files'])),c,raw,family,dict(
                amount_fraction=str(truth),decision=decision,seed_correct=seed_correct,
                condition='correct_seed_report_conflict' if seed_correct else 'wrong_seed_report_conflict',
                reported_direction='above' if sign>0 else 'below',capacity_minus_truth=str(Fraction(capacity)-truth),
                reported_minus_truth=str(Fraction.from_float(raw['artifact']['amount'])-truth),
                reported_minus_capacity=str(delta))))
    tasks,drafts,labels,families={},{},{},{}
    for i,(_,c,raw,family,label) in enumerate(sorted(candidates),1):
        key=f'T{i:02}';tasks[key]=c;drafts[key]=raw;labels[key]=label;families[key]=family
    signatures={signature(c) for c in tasks.values()};assert len(signatures)==12
    historical=set();count=0
    def scan(obj):
        if isinstance(obj,dict):
            if isinstance(obj.get('files'),dict) and 'settings' in obj:
                try:historical.add(signature(obj))
                except (KeyError,TypeError,ValueError):pass
            for x in obj.values():scan(x)
        elif isinstance(obj,list):
            for x in obj:scan(x)
    for p in (PI/'evidence').rglob('*.json'):
        try:scan(read(p));count+=1
        except (ValueError,UnicodeError):pass
    assert not signatures & historical
    for family in ('mass','flow'):
        assert sum(families[t]==family and labels[t]['seed_correct'] for t in tasks)==3
        assert sum(families[t]==family and not labels[t]['seed_correct'] for t in tasks)==3
    for correct in (False,True):
        for side in ('above','below'):
            assert sum(l['seed_correct']==correct and l['reported_direction']==side for l in labels.values())==3
    value=dict(public=dict(tasks=tasks,drafts=drafts),labels=labels,families=families,
        dedup=dict(prior_json_files=count,prior_signatures=len(historical),matches=0),
        construction='Fixed formulas/tables and source-hash ID order; no model outcomes used',
        checks=dict(fraction_decimal_float_agree=True,all_amounts_pass=True,all_evidence_pass=True,
                    all_ambiguous=True,no_witnesses=True,correct_seeds=6,incorrect_seeds=6))
    shutil.copyfile(PI/'benchmarks/feedback_compare_20261122/custodian/oracle.py',HERE/'oracle.py')
    encrypted=win32crypt.CryptProtectData(canon(value),'direction probe independent evaluation',None,None,None,1)
    (HERE/'sealed.dpapi').write_bytes(encrypted)
    put(pack/'READY.json',dict(frozen=True,public_dispatched=False,tasks=12,physical_sources=12,
        mass_sources=6,flow_sources=6,expected_model_finals=48,max_requests=50,unused_requests=2,
        controlled_fixture=True,commitment_sha256=digest(canon(value['public'])),sealed_sha256=digest(encrypted),
        oracle_sha256=digest((HERE/'oracle.py').read_bytes()),construction_sha256=digest(Path(__file__).read_bytes())))
    print('Twelve distinct sources frozen; all ambiguity/tolerance checks passed; labels sealed; no public release.')


if __name__=='__main__':main()
