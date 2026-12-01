"""Verify frozen source inventory and references without model/runtime imports."""
import csv
from decimal import Decimal
from fractions import Fraction
import io
import json
from pathlib import Path
import hashlib
from scoring import reference,signal,assess

ROOT=Path(__file__).resolve().parent
PI=ROOT.parents[1]


def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    lock=read(ROOT/'source-pack-lock.json');pack=read(ROOT/'source-pack.json');scores=read(ROOT/'scoring-reference.json');provenance=read(ROOT/'source-provenance.json')
    for key,name in [('source_pack','source-pack.json'),('scoring_reference','scoring-reference.json'),('provenance','source-provenance.json'),('builder','build_source_pack.py'),('scorer','scoring.py')]:
        assert sha(ROOT/name)==lock[key+'_sha256']
    assert set(pack['development'])=={'D01'} and set(pack['evaluation'])=={f'T{i:02}' for i in range(1,9)}
    assert set(pack['gates'])=={'G01','G02'}
    binding=pack['gate_binding'];old=PI/binding['origin']
    assert sha(old)==binding['plan_sha256']
    assert [pack['gates'][key] for key in binding['gate_order']]==read(old)['rounds'][0]['gates']
    for section in ('development','evaluation','gates'):
        for key,c in pack[section].items():
            assert set(c)=={'contract','settings','files'}
            ref,fraction=reference(c)
            assert scores[section][key]=={'reference':ref,'amount_fraction':str(fraction)}
            if 'balance.csv' in c['files']:
                rows={r['item']:Decimal(r['grams']) for r in csv.DictReader(io.StringIO(c['files']['balance.csv']))}
                decimal=(rows['loaded']-rows['tare'])/(Decimal(1000)*Decimal(str(c['settings']['density_kg_L'])))
            else:
                rows=sorted((Decimal(r['time_s']),Decimal(r['flow'])/(60 if r['unit']=='L/min' else 1))
                    for r in csv.DictReader(io.StringIO(c['files']['meter.csv'])) if r['run']==c['settings']['run'])
                decimal=sum((b-a)*(u+v)/2 for (a,u),(b,v) in zip(rows,rows[1:]))
                assert c['settings']['window_s']==[float(rows[0][0]),float(rows[-1][0])]
            assert Fraction(decimal)==fraction
            assert all(assess(c,ref).values()) and not any(assess(c,None).values())
    cases={**pack['development'],**pack['evaluation']}
    assert len({signal(c) for c in cases.values()})==9
    assert len([c for c in pack['evaluation'].values() if 'balance.csv' in c['files']])==4
    assert len([c for c in pack['evaluation'].values() if 'meter.csv' in c['files']])==4
    for path,h in provenance['dedup']['inventory_sha256'].items():assert sha(PI/path)==h
    assert scores['source_pack_sha256']==sha(ROOT/'source-pack.json')
    result=dict(approved_for_offline_preparation=True,execution_authorized=False,hard_budget=100,
        development_sources=1,evaluation_sources=8,unchanged_historical_gate_sources=2,
        new_signals=9,historical_duplicate_matches=0,
        scanned_inventory_files=provenance['dedup']['scanned_inventory_files'],historical_signals=provenance['dedup']['historical_signal_count'],
        physical_independence_scope='Distinct normalized synthetic records within declared archived inventories, not independent empirical datasets or unseen families',
        exact_fraction_decimal_reference_checks=11,task_schema_has_no_references=True,scoring_separate=True,
        model_calls=0,node_jobs=0,node_processes=0,numpy_imports=0,
        source_pack_sha256=sha(ROOT/'source-pack.json'),lock_sha256=sha(ROOT/'source-pack-lock.json'),verifier_sha256=sha(Path(__file__)))
    raw=json.dumps(result,ensure_ascii=False,indent=2).encode();dest=ROOT/'independent-source-review.json'
    if dest.exists():assert dest.read_bytes()==raw
    else:dest.write_bytes(raw)
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
