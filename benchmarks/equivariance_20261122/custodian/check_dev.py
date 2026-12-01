"""Offline audit restricted to exposed development inputs; does not open the new vault."""
import sys
from oracle import *
OUT=PI/"evidence/order50-20261122"
sys.path.insert(0,str(PI))
from source_view import review
def main():
    plan=read(OUT/"plan.json")
    parent=plan["parent"]
    assert digest((PI/"evidence/replay50-20261122/versions.json").read_bytes())==plan["previous_lock"]
    assert all(digest((OUT/"source"/f).read_bytes())==n for f,n in plan["hashes"].items())
    def compute(c):
        n,d=reference(c)
        a=dict(amount=float(n),decision=d,evidence=list(c["files"]))
        decisions=[]
        for inc in (0,.75):
            decisions.append(review({**c,"raw":{"artifact":dict(a,amount=float(n)+inc)}},parent)["passed"])
        return dict(exact_litres=str(n),correct_accepted=decisions[0],wrong_accepted=decisions[1])
    pairs=[]
    for c in plan["current"]:
        file=c["files"]["meter.csv"]
        header,*rows=file.splitlines()
        flipped={**c,"files":{"meter.csv":"\n".join([header,*reversed(rows)])+"\n"}}
        a,b=compute(c),compute(flipped)
        assert a["exact_litres"]==b["exact_litres"]
        pairs.append(dict(original=a,reordered=b,correct_flip=a["correct_accepted"]!=b["correct_accepted"]))
    report=dict(scope="previously exposed development inputs only",plan_sha256=digest((OUT/"plan.json").read_bytes()),
                model_calls=0,independent_slots_dispatched=0,feedback_pairs=pairs,gates=[compute(c) for c in plan["gates"]])
    put(PACK/"custodian/development-audit.json",report)
    print(json.dumps(report))
if __name__=="__main__":main()

