"""Maintenance-side exact reference and unchanged three-field scoring; stdlib only."""
import csv
from fractions import Fraction
import io
import math


def reference(case):
    if 'balance.csv' in case['files']:
        rows={r['item']:Fraction(r['grams']) for r in csv.DictReader(io.StringIO(case['files']['balance.csv']))}
        amount=(rows['loaded']-rows['tare'])/(1000*Fraction(str(case['settings']['density_kg_L'])))
    else:
        points=signal(case)[1]
        amount=sum((b-a)*(u+v)/2 for (a,u),(b,v) in zip(points,points[1:]))
    return {'amount':float(amount),'decision':'release' if amount<=Fraction(str(case['settings']['capacity_L'])) else 'hold',
            'evidence':sorted(case['files'])},amount


def signal(case):
    if 'balance.csv' in case['files']:
        rows=csv.DictReader(io.StringIO(case['files']['balance.csv']))
        return ('mass',tuple(sorted((r['item'],Fraction(r['grams'])) for r in rows)))
    data=sorted((Fraction(r['time_s']),Fraction(r['flow'])/(60 if r['unit']=='L/min' else 1))
                for r in csv.DictReader(io.StringIO(case['files']['meter.csv'])) if r['run']==case['settings']['run'])
    assert len(data)>=2 and len({t for t,_ in data})==len(data)
    return ('flow',tuple(data))


def assess(case,artifact):
    expected,_=reference(case);obj=artifact if isinstance(artifact,dict) else {}
    value=obj.get('amount')
    return dict(amount=type(value) in (int,float) and math.isfinite(value) and abs(value-expected['amount'])<=1e-8,
                decision=obj.get('decision')==expected['decision'],evidence=obj.get('evidence')==expected['evidence'])
