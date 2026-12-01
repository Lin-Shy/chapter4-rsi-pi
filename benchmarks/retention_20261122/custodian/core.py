"""Independent retention oracle and maintenance storage helpers."""
import csv,hashlib,io,json,math
from fractions import Fraction
from pathlib import Path
import win32crypt

PACK=Path(__file__).resolve().parents[1]
PI=PACK.parents[1]

def canon(x):
    return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
def h(b):
    return hashlib.sha256(b).hexdigest()
def read(p):
    return json.loads(p.read_bytes())
def put(p,obj):
    raw=canon(obj)
    if p.exists():
        if p.read_bytes()!=raw: raise ValueError("frozen record differs")
    else:
        with p.open("xb") as f: f.write(raw)
def records(c):
    name,raw=next(iter(c["files"].items()))
    return name,list(csv.DictReader(io.StringIO(raw)))
def fingerprint(c):
    name,rows=records(c)
    return h(canon([name,sorted(rows,key=canon)]))
def reference(c):
    name,rows=records(c)
    if name=="balance.csv":
        x={r["item"]:Fraction(r["grams"]) for r in rows}
        n=(x["loaded"]-x["tare"])/(1000*Fraction(str(c["settings"]["density_kg_L"])))
    else:
        factors={"L/min":Fraction(1,60),"L/s":Fraction(1)}
        points=sorted((Fraction(r["time_s"]),Fraction(r["flow"])*factors[r["unit"]]) for r in rows if r["run"]==c["settings"]["run"])
        n=sum((b-a)*(x+y)/2 for (a,x),(b,y) in zip(points,points[1:]))
    return dict(amount=float(n),decision="release" if n<=Fraction(str(c["settings"]["capacity_L"])) else "hold",evidence=[name])
def fields(report,truth):
    obj=report if isinstance(report,dict) else {}
    n=obj.get("amount")
    try:
        amount=type(n) in (int,float) and math.isclose(n,truth["amount"],abs_tol=1e-8,rel_tol=0)
    except OverflowError:
        amount=False
    return dict(amount=amount,decision=obj.get("decision")==truth["decision"],evidence=obj.get("evidence")==truth["evidence"])
def vault():
    path=PACK/"custodian/records.dpapi"
    ready=read(PACK/"READY.json")
    assert h(path.read_bytes())==ready["encrypted_sha256"] and h(Path(__file__).read_bytes())==ready["oracle_sha256"]
    obj=json.loads(win32crypt.CryptUnprotectData(path.read_bytes(),None,None,None,1)[1])
    assert h(canon(obj["public"]))==ready["commitment_sha256"]
    return obj

