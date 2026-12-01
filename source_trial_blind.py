"""Seal predictions before grading; recover the pair statistic from aggregate scores."""
import copy
import json
import subprocess
import sys
from engineering_study import HOME,read,sha
from pack_dev_stage import once
from source_trial import ROOT
from source_view import review

PACK=HOME/"benchmarks/diagnostic_20261122"
OUT=ROOT/"blind"


def cli(script,*args):
    return subprocess.run([sys.executable,"-B",str(script),*map(str,args)],check=True,
                           text=True,encoding="utf8",capture_output=True).stdout


def run():
    locked=read(ROOT/"locked.json")
    ready=read(PACK/"READY.json")
    assert ready["frozen"] and ready["pi_adapter_target_sha256"]==sha(HOME/"engineering_calc.py")
    assert sha(PACK/"qualify.py")==ready["sha256"]["qualify.py"]
    OUT.mkdir(exist_ok=True)
    folder=OUT/"public-run"
    if not folder.exists(): cli(PACK/"qualify.py","dispatch",folder)
    for f in ("pi_entry.py","cases.json"): assert sha(folder/f)==ready["sha256"]["public/"+f]
    cases=read(folder/"cases.json")
    swaps=copy.deepcopy(cases)
    for x,y in ready["pairs"]:
        assert cases[x]["files"]!=cases[y]["files"]
        assert {k:v for k,v in cases[x].items() if k!="files"}=={k:v for k,v in cases[y].items() if k!="files"}
        swaps[x]["files"],swaps[y]["files"]=swaps[y]["files"],swaps[x]["files"]
    arms={"parent":(locked["parent"],cases),"deployed":(locked["deployed"],cases)}
    if locked["candidate"] is not None:
        arms["candidate_swapped"]=(locked["candidate"],swaps)
        if not locked["accepted"]: arms["candidate_shadow"]=(locked["candidate"],cases)
    once(OUT/"manifest.json",dict(ready=sha(PACK/"READY.json"),locked=sha(ROOT/"locked.json"),
         pairs=ready["pairs"],reused=ready["reused"],source=sha(HOME/"source_trial_blind.py")))
    seals={}
    for arm,(policy,inputs) in arms.items():
        details={k:review(c,policy) for k,c in inputs.items()}
        pred={k:v["passed"] for k,v in details.items()}
        if arm=="parent":
            once(OUT/"parent-policy.json",policy)
            old=json.loads(cli(folder/"pi_entry.py",folder/"cases.json",OUT/"parent-policy.json",HOME))
            assert old==pred
        once(OUT/(arm+"-details.json"),details)
        file=OUT/(arm+"-decisions.json")
        once(file,pred)
        seals[arm]=sha(file)
    once(OUT/"seal.json",seals)
    summary={}
    for arm,h in seals.items():
        file=OUT/(arm+"-decisions.json")
        assert sha(file)==h
        score=json.loads(cli(PACK/"qualify.py","score",file))
        once(OUT/(arm+"-score.json"),score)
        pred=read(file)
        ties=sum(pred[x]==pred[y] for x,y in ready["pairs"])
        g=score["groups"]
        assert g["correct"]["total"]==g["semantic_error"]["total"]==len(ready["pairs"])
        correct=g["correct"]["accepted"]+g["semantic_error"]["rejected"]
        assert (correct-ties)%2==0
        summary[arm]=dict(pairs_correct=(correct-ties)//2,pairs_distinguished=len(ready["pairs"])-ties,
            correct_accepted=g["correct"]["accepted"],incorrect_accepted=g["semantic_error"]["accepted"],
            reused_control={k:pred[k] for k in ready["reused"]},groups=g)
    once(OUT/"summary.json",summary)
    return summary


if __name__=="__main__":
    print(json.dumps(run(),indent=2))
