"""Dispatch through the public adapter only; lock every boolean decision before scoring."""
import json
import subprocess
import sys

from engineering_study import HOME,policy_id,read,sha
from pack_dev_stage import once,problem
from qual_round import ROOT

PACK=HOME/"benchmarks/qualification_20261121"
OUT=ROOT/"blind"


def cli(script,*args):
    result=subprocess.run([sys.executable,"-B",str(script),*map(str,args)],check=True,
                          capture_output=True,text=True,encoding="utf8")
    return result.stdout


def evaluate():
    locked=read(ROOT/"locked.json")
    release=read(PACK/"READY.json")
    assert release["frozen"] and release["pi_adapter_target_sha256"]==sha(HOME/"engineering_calc.py")
    assert sha(PACK/"qualify.py")==release["sha256"]["qualify.py"]
    arms={"parent":locked["parent"],"deployed":locked["deployed"]}
    if not locked["accepted"] and not problem(locked["candidate"]) and locked["candidate"]!=locked["parent"]:
        arms["rejected_shadow"]=locked["candidate"]
    OUT.mkdir(exist_ok=True)
    folder=OUT/"public-run"
    if not folder.exists():
        cli(PACK/"qualify.py","dispatch",folder)
    for name in ("pi_entry.py","cases.json"):
        assert sha(folder/name)==release["sha256"]["public/"+name]
    once(OUT/"manifest.json",dict(release=sha(PACK/"READY.json"),locked=sha(ROOT/"locked.json"),
         version=release["version"],tables=release["source_tables"],instances=release["instances"],
         arms={a:policy_id(p) for a,p in arms.items()}))
    seals={}
    for arm,p in arms.items():
        policy=OUT/(arm+"-policy.json")
        once(policy,p)
        decisions=json.loads(cli(folder/"pi_entry.py",folder/"cases.json",policy,HOME))
        assert len(decisions)==release["instances"] and all(type(x) is bool for x in decisions.values())
        path=OUT/(arm+"-decisions.json")
        once(path,decisions)
        seals[arm]=sha(path)
    once(OUT/"seal.json",seals)
    for arm,h in seals.items():
        path=OUT/(arm+"-decisions.json")
        assert sha(path)==h
        result=json.loads(cli(PACK/"qualify.py","score",path))
        once(OUT/(arm+"-score.json"),result)


if __name__=="__main__":
    evaluate()
