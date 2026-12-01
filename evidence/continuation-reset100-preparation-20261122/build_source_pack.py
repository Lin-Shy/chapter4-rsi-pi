"""Fixed-formula new sources, historical gate binding, no outcome-based selection."""
import copy
import csv
from decimal import Decimal
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
from scoring import reference,signal,assess

OUT=Path(__file__).resolve().parent
PI=OUT.parents[1]


def read(p):return json.loads(p.read_bytes())
def canon(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def put(p,x):
    raw=canon(x)
    if p.exists():assert p.read_bytes()==raw,'Frozen file differs: '+str(p)
    else:p.write_bytes(raw)


def main():
    prior_path=PI/'evidence/consistent50-20261122/plan.json';prior=read(prior_path)
    old_gates=prior['rounds'][0]['gates']
    mass_template=next(c for c in old_gates if 'balance.csv' in c['files'])
    flow_template=next(c for c in old_gates if 'meter.csv' in c['files'])
    evaluation={};decimal_amounts={};families={}
    for i in range(4):
        t=f'T{i+1:02}';c=copy.deepcopy(mass_template)
        amount=Decimal('8.713')+Decimal('.317')*i
        density=Decimal('1.024')+Decimal('.007')*i;tare=Decimal(3011+191*i)
        rows=[('loaded',tare+amount*density*1000),('tare',tare)]
        if i%2:rows.reverse()
        c['files']={'balance.csv':'item,grams\n'+''.join(f'{a},{b}\n' for a,b in rows)}
        c['settings']={'density_kg_L':float(density),'capacity_L':float(amount+[Decimal('.25'),Decimal('-.25'),Decimal('.6'),Decimal('-.6')][i])}
        evaluation[t]=c;families[t]='mass';decimal_amounts[t]=amount
    def flow_case(i):
        c=copy.deepcopy(flow_template)
        times=[0,3+i,8+2*i,15+3*i]
        rates=[Decimal(211+17*i)/100,Decimal(327+13*i)/100,Decimal(173+19*i)/100,Decimal(389+11*i)/100]
        amount=sum(Decimal(b-a)*(u+v)/2 for a,b,u,v in zip(times,times[1:],rates,rates[1:]))
        rows=[f'water,{t},{v*60},L/min' for t,v in zip(times,rates)]
        rows.insert(2,f'prior,0,{703+29*i},L/min')
        if i%2:rows.reverse()
        c['files']={'meter.csv':'run,time_s,flow,unit\n'+'\n'.join(rows)+'\n'}
        delta=[Decimal('.25'),Decimal('-.25'),Decimal('.6'),Decimal('-.6'),Decimal('.4')][i]
        c['settings']={'run':'water','window_s':[0,times[-1]],'max_gap_s':max(b-a for a,b in zip(times,times[1:])),
                       'requested_unit':'L','capacity_L':float(amount+delta)}
        return c,amount
    for i in range(4):
        t=f'T{i+5:02}';c,amount=flow_case(i)
        evaluation[t]=c;families[t]='flow';decimal_amounts[t]=amount
    development,amount=flow_case(4);decimal_amounts['D01']=amount;families['D01']='flow'
    sections={'development':{'D01':development},'evaluation':evaluation,
              'gates':{f'G{i+1:02}':copy.deepcopy(c) for i,c in enumerate(old_gates)}}
    scoring={}
    for section,cases in sections.items():
        scoring[section]={}
        for key,c in cases.items():
            assert set(c)=={'contract','settings','files'}
            expected,exact=reference(c)
            if key in decimal_amounts:assert exact==Fraction(decimal_amounts[key])
            assert all(assess(c,expected).values())
            assert not any(assess(c,None).values())
            wrong=copy.deepcopy(expected);wrong['decision']='hold' if expected['decision']=='release' else 'release'
            assert not assess(c,wrong)['decision']
            scoring[section][key]={'reference':expected,'amount_fraction':str(exact)}
    new_cases={**sections['development'],**evaluation}
    signatures={signal(c) for c in new_cases.values()};assert len(signatures)==9
    assert not signatures & {signal(c) for c in old_gates}
    # Read declared task/plan inventories only, not model outputs or scores.
    paths=set()
    for pattern in ('**/plan.json','**/tasks.json','**/source-pack.json'):
        paths.update((PI/'evidence').glob(pattern))
    paths={p for p in paths if OUT not in p.parents and 'source' not in p.relative_to(PI/'evidence').parts}
    historical=set();errors=[]
    def scan(obj):
        if isinstance(obj,dict):
            if isinstance(obj.get('files'),dict) and isinstance(obj.get('settings'),dict):
                try:historical.add(signal(obj))
                except (KeyError,ValueError,TypeError,AssertionError):pass
            for value in obj.values():scan(value)
        elif isinstance(obj,list):
            for value in obj:scan(value)
    inventory={}
    for p in sorted(paths):
        try:scan(read(p));inventory[str(p.relative_to(PI))]=sha(p)
        except (ValueError,UnicodeError):errors.append(str(p.relative_to(PI)))
    assert not errors and not signatures & historical
    gate_binding={'origin':'evidence/consistent50-20261122/plan.json','plan_sha256':sha(prior_path),
                  'round_index':0,'gate_order':['G01','G02'],'cases_sha256':hashlib.sha256(canon(old_gates)).hexdigest()}
    pack=dict(schema='continuation-reset-source-pack-v1',**sections,gate_binding=gate_binding)
    put(OUT/'source-pack.json',pack)
    put(OUT/'scoring-reference.json',dict(schema='continuation-reset-scoring-v1',source_pack_sha256=sha(OUT/'source-pack.json'),
        roles='Maintenance only; evaluation references never enter agent prompts or proposals',**scoring))
    put(OUT/'source-provenance.json',dict(schema='continuation-reset-provenance-v1',new_sources=9,evaluation_sources=8,
        development_sources=1,evaluation_families={'mass':4,'flow':4},families=families,
        construction='Fixed formulas/tables declared in builder, before any new run; no model outputs or scores read',
        exposure='Known synthetic mass/flow families; nine newly authored records, not nine independently collected empirical datasets. D01 shared by both development arms. Gates are historically exposed and deliberately reused unchanged. Evaluation sources reserved for four locked checkpoints; no model dispatch yet.',
        dedup={'new_signal_count':9,'historical_signal_count':len(historical),'matches':0,'scanned_inventory_files':len(inventory),
               'scope':'Structured cases in evidence plan.json/tasks.json/source-pack.json inventories; not a claim about unpublished encrypted or external materials','inventory_sha256':inventory},gate_binding=gate_binding,
        scoring_isolated=True,model_calls=0,node_jobs=0,local_solver_calls=0))
    put(OUT/'source-pack-lock.json',dict(status='offline_prepared_not_authorized_for_execution',source_pack_sha256=sha(OUT/'source-pack.json'),
        scoring_reference_sha256=sha(OUT/'scoring-reference.json'),provenance_sha256=sha(OUT/'source-provenance.json'),
        builder_sha256=sha(Path(__file__)),scorer_sha256=sha(OUT/'scoring.py'),
        all_gate_cases_exactly_original=True,all_new_references_fraction_decimal_checked=True,
        hard_budget=100,paid_execution_authorized=False,model_calls=0))
    print('Prepared 1 shared development + 8 evaluation sources; original 2 gates unchanged; references separate.')


if __name__=='__main__':main()
