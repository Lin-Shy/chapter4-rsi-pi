"""Check the five locked checkpoints and publish only committed unlabelled views."""
import os,tempfile
from oracle import *
OUT=PI/"evidence/delivery50-20261122"
ARMS=("parent","C1","R1","C2","R2")
def ph(obj):
    return digest(json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode())
def validate_suite(v):
    p=v["public"];roles=v["roles"]
    src=[p["tasks"][roles[k]] for k in ("anchor","order","unit")]
    a,o,u=[list(csv.DictReader(io.StringIO(c["files"]["meter.csv"]))) for c in src]
    assert len({canon([c["contract"],c["settings"]]) for c in src})==1
    assert sorted(a,key=canon)==sorted(o,key=canon) and a!=o
    assert len(a)==len(u) and all(x["run"]==y["run"] and x["time_s"]==y["time_s"] and
        x["unit"]=="L/min" and y["unit"]=="L/s" and Fraction(x["flow"])==60*Fraction(y["flow"]) for x,y in zip(a,u))
    assert all(reference(c)==(Fraction(169,10),"hold") for c in src)
    assert reference(p["tasks"][roles["mass"]])==(Fraction(8,5),"release")
    for ok in (True,False):
        raw=[]
        for k in ("anchor","order","unit","mass"):
            key,= [key for key,l in v["labels"].items() if l["role"]==k and l["correct"]==ok]
            c=p["cases"][key]
            assert all(assess(c,c["raw"]["artifact"]).values())==ok
            if k!="mass":raw.append(canon(c["raw"]))
        assert len(set(raw))==1
def main():
    v=vault();validate_suite(v)
    plan=read(OUT/"plan.json");lock=read(OUT/"versions.json")
    pin=digest((OUT/"versions.json").read_bytes())
    assert pin==read(OUT/"lock-digest.json")["sha256"] and set(lock["policies"])==set(ARMS)
    assert all(digest((OUT/"source"/f).read_bytes())==h for f,h in plan["hashes"].items())
    assert plan["parent"]==lock["policies"]["parent"] and lock["deployed"]==read(OUT/"development.json")["deployment"]
    assert plan["limit"]==50 and digest((PI/"evidence/replay50-20261122/versions.json").read_bytes())==plan["previous_lock"]
    for arm in ARMS[1:]:
        x=read(OUT/"events"/(arm+"-proposal.json"))
        assert ph(lock["policies"][arm]).startswith(x["version"]) and len(x["version"])>=12
    # Recheck the latest protocol's flow and weighing inputs in addition to the freeze-time scan.
    def sig(c):
        if "meter.csv" in c["files"]:return sorted(points(c))
        return sorted(tuple(sorted(row.items())) for row in csv.DictReader(io.StringIO(c["files"]["balance.csv"])))
    for c in [*plan["current"],*plan["gates"],*plan["mass_current"]]:
        assert all(sig(c)!=sig(t) for t in v["public"]["tasks"].values())
    pin_record=dict(versions_sha256=pin,policies={a:ph(p) for a,p in lock["policies"].items()},
                    plan_sha256=digest((OUT/"plan.json").read_bytes()),commitment_sha256=digest(canon(v["public"])))
    put(PACK/"custodian/lock-pin.json",pin_record)
    dest=OUT/"delivery-public"
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            stage=Path(tmp)/"inputs";stage.mkdir()
            for k,val in v["public"].items():put(stage/(k+".json"),val)
            os.rename(stage,dest)
    assert set(f.name for f in dest.iterdir())=={"tasks.json","cases.json"} and all(read(dest/(k+".json"))==x for k,x in v["public"].items())
    put(OUT/"handoff.json",dict(lock_sha256=pin,commitment_sha256=pin_record["commitment_sha256"],tasks=4,cases=8,arms=5,
                               public=dest.name,expected_deliveries=20,expected_judgments=40,version="1.0.0"))
    print("Released four tasks and eight unlabelled reports after verifying five-version lock")
if __name__=="__main__":main()

