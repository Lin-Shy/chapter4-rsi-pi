"""Reconcile sealed decisions from the actual consumer to the independent reference."""
import copy,hashlib,json,subprocess,sys
from pathlib import Path
from reference import assess
PACK=Path(__file__).resolve().parents[1]
PI=PACK.parents[1]
RUN=PI/"evidence/source-interface-20261122"
B=RUN/"blind"
def read(path):
    return json.loads(path.read_bytes())
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    freeze=read(PACK/"READY.json")
    protocol=read(B/"manifest.json")
    locked=read(RUN/"locked.json")
    assert protocol["ready"]==sha(PACK/"READY.json") and protocol["locked"]==sha(RUN/"locked.json")
    for f in ("cases.json","pi_entry.py"):
        assert sha(B/"public-run"/f)==freeze["sha256"]["public/"+f]
    plan=read(RUN/"plan.json")
    for f in ("source_view.py","engineering_calc.py"):
        assert sha(RUN/"source"/f)==sha(PI/f)
        assert sha(PI/f) in plan["hashes"].values()
    sys.path.insert(0,str(RUN/"source"))
    from source_view import review
    cases=read(B/"public-run/cases.json")
    ref={k:assess(c)["correct"] for k,c in cases.items()}
    pairs=freeze["pairs"]
    swapped=copy.deepcopy(cases)
    for a,b in pairs:
        swapped[a]["files"],swapped[b]["files"]=cases[b]["files"],cases[a]["files"]
    results={}
    for arm,h in read(B/"seal.json").items():
        decisions=B/(arm+"-decisions.json")
        score=B/(arm+"-score.json")
        assert sha(decisions)==h
        v=read(decisions)
        inputs=swapped if arm=="candidate_swapped" else cases
        policy=locked[arm if arm in ("parent","deployed") else "candidate"]
        computed={k:review(c,policy) for k,c in inputs.items()}
        assert computed==read(B/(arm+"-details.json")) and {k:d["passed"] for k,d in computed.items()}==v
        replay=json.loads(subprocess.check_output([sys.executable,"-B",str(PACK/"qualify.py"),"score",str(decisions)]))
        assert replay==read(score)
        actual=[v[a]==ref[a] and v[b]==ref[b] for a,b in pairs]
        assert sum(actual)==read(B/"summary.json")[arm]["pairs_correct"]
        results[arm]=dict(decisions=decisions.relative_to(PI).as_posix(),decisions_sha256=h,score=score.relative_to(PI).as_posix(),
                          score_sha256=sha(score),both_correct_by_pair=actual,pairs_correct=sum(actual),
                          pairs_distinguished=sum(v[a]!=v[b] for a,b in pairs),reused_control_accepted=v["D07"],metrics=replay,
                          source_swapped=arm=="candidate_swapped")
    print(json.dumps(dict(version=freeze["version"],ready_sha256=protocol["ready"],locked_sha256=protocol["locked"],
                          qualification_calls=0,pairs=pairs,seal=(B/"seal.json").relative_to(PI).as_posix(),
                          seal_sha256=sha(B/"seal.json"),accepted=locked["accepted"],arms=results),indent=2))
if __name__=="__main__":
    main()

