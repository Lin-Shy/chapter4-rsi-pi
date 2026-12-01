from core import *
import sys
sys.path.insert(0,str(PI))
from source_view import review
from engineering_calc import materialize
def main():
    if sys.argv[1:]==["--active"]:
        from handoff import full
        v=full()
    else:
        v=vault()
    cases=v["public"]["cases"]
    res={}
    for k,c in cases.items():
        truth=reference(c)
        a,_,w,errors=materialize(c["raw"],c["files"])
        assert not errors
        correct=all(fields(a,truth).values())
        assert correct==v["labels"][k]["correct"]
        if w: assert w["/amount"]==a["amount"]
        row=res.setdefault(v["labels"][k]["family"],dict(correct=0,wrong=0,correct_omitted=0,wrong_consistent=0))
        row["correct" if correct else "wrong"]+=1
        row["correct_omitted"]+=correct and not w
        row["wrong_consistent"]+=not correct and bool(w)
        assert review(c,{"checks":["object","resolved"],"source_rules":[]})["passed"] is True
    total=len(cases)//4
    assert all(x["correct"]==x["wrong"]==total and x["correct_omitted"]>=1 and x["wrong_consistent"]>=1 for x in res.values())
    print(json.dumps(dict(families=res,model_calls=0,payload_commitment_verified=True,exposure_sources=v["exposure"]["existing_source_signatures"]),indent=2))
if __name__=="__main__":main()

