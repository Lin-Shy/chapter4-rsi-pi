"""Independent exact-arithmetic verification, kept on the maintenance side."""
import csv,hashlib,io,json,math
from fractions import Fraction
from pathlib import Path
import win32crypt
PACK=Path(__file__).resolve().parents[1]
PI=PACK.parents[1]
def read(p):return json.loads(p.read_bytes())
def canon(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
def digest(b):return hashlib.sha256(b).hexdigest()
def put(p,obj):
    raw=canon(obj)
    if p.exists():
        if p.read_bytes()!=raw:raise ValueError("existing frozen record differs")
    else:
        with p.open("xb") as f:f.write(raw)
def points(c):
    selected=[r for r in csv.DictReader(io.StringIO(c["files"]["meter.csv"])) if r["run"]==c["settings"]["run"]]
    scale={"L/min":Fraction(1,60),"L/s":Fraction(1)}
    return [(Fraction(r["time_s"]),Fraction(r["flow"])*scale[r["unit"]]) for r in selected]
def reference(c):
    if "balance.csv" in c["files"]:
        rows={x["item"]:Fraction(x["grams"]) for x in csv.DictReader(io.StringIO(c["files"]["balance.csv"]))}
        volume=(rows["loaded"]-rows["tare"])/(1000*Fraction(str(c["settings"]["density_kg_L"])))
        return volume,"release" if volume<=Fraction(str(c["settings"]["capacity_L"])) else "hold"
    data=sorted(points(c))
    assert len(set(t for t,_ in data))==len(data)>=2
    volume=sum((t1-t0)*(v0+v1)/2 for (t0,v0),(t1,v1) in zip(data,data[1:]))
    return volume,"release" if volume<=Fraction(str(c["settings"]["capacity_L"])) else "hold"
def assess(c,report):
    n,d=reference(c)
    a=report if isinstance(report,dict) else {}
    v=a.get("amount")
    try: match=type(v) in (int,float) and math.isclose(v,float(n),rel_tol=0,abs_tol=1e-8)
    except OverflowError: match=False
    return dict(amount=match,decision=a.get("decision")==d,evidence=a.get("evidence")==list(c["files"]))
def vault():
    r=read(PACK/"READY.json")
    b=(PACK/"custodian/sealed.dpapi").read_bytes()
    assert digest(b)==r["sealed_sha256"] and digest(Path(__file__).read_bytes())==r["oracle_sha256"]
    v=json.loads(win32crypt.CryptUnprotectData(b,None,None,None,1)[1])
    assert digest(canon(v["public"]))==r["commitment_sha256"]
    return v

