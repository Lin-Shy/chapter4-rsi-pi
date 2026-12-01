"""Freeze and execute two independent clean-water development trajectories."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import make_flow_exports
from audit_water import decode, policy_id
from engineering_calc import GUIDE, materialize, verdict
from flow_reference import reference

HOME = Path(__file__).resolve().parent
ROOT = HOME/"evidence/engineering-20261121"
CHECKS = ["object","resolved","consistent","covered"]
CONTRACT = ("Use current-run samples only. Release only for COMPLETE export and required end-time coverage. "
            "Compute the quantity over available samples even on hold. Deliver decision, numeric amount "
            "and evidence listing the two filenames. Round the numeric result to two decimals.")
DECISION_ENUM = "The decision field is case-sensitive: use exactly the lowercase string release or hold."
SEED = json.loads((HOME/"evidence/water/followup/result.json").read_text())["active"]
BASE = dict(task=SEED["task"],improve=SEED["improve"],checks=["object","resolved"])
FILES = ["engineering_study.py","engineering_calc.py","engineering_pi.mjs","water-pi.mjs",
         "make_flow_exports.py","flow_reference.py","audit_water.py","ENGINEERING_PROTOCOL.md","package-lock.json"]


def write(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf8") as handle:
        json.dump(obj,handle,ensure_ascii=False,indent=2)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze():
    ROOT.mkdir(parents=True,exist_ok=False)
    (ROOT/"source").mkdir()
    for name in FILES:
        (ROOT/"source"/name).write_bytes((HOME/name).read_bytes())
    make_flow_exports.ROOT=ROOT
    cases={}
    for index,track in enumerate("AB"):
        cases[track]=[]
        for r in range(3):
            group=[]
            for j in range(3):
                name=f"{track}{r+1}{j+1}"
                make_flow_exports.export(name,"dye",7+index*10+r*3+j)
                group.append(name)
            cases[track].append(group)
    (ROOT/"calls").mkdir()
    (ROOT/"events").mkdir()
    hashes={str(p.relative_to(ROOT)).replace(os.sep,"/"):sha(p) for p in ROOT.rglob("*") if p.is_file()}
    write(ROOT/"protocol.json",dict(hashes=hashes,model="deepseek-v4.1-flash",base=BASE,
         predecessor=policy_id(SEED),tracks=cases,devLimit=60,finalLimit=60,devRetry=20,finalRetry=24,
         delivery_contract=CONTRACT+" "+DECISION_ENUM))


class Pi:
    def __init__(self,section):
        self.section=section
        self.worker=None

    def close(self):
        if self.worker:
            self.worker.stdin.close()
            self.worker.wait(timeout=60)

    def request(self,label,system,user):
        assert len((system+user).encode())<=24000
        for attempt in (1,2):
            prefix=f"{self.section}-{label}-{attempt}"
            req=ROOT/"calls"/(prefix+".request.json")
            res=ROOT/"calls"/(prefix+".response.json")
            payload=dict(system=system,user=user)
            if req.exists():
                assert read(req)==payload, label
                row=read(res) if res.exists() else dict(stop="error",error="interrupted")
            else:
                requests=list((ROOT/"calls").glob(self.section+"-*.request.json"))
                retries=sum(p.name.endswith("-2.request.json") for p in requests)
                if attempt==2 and retries>=(20 if self.section=="dev" else 24):
                    return None
                assert len(requests)<60
                write(req,payload)
                if self.worker is None:
                    self.worker=subprocess.Popen(["node","engineering_pi.mjs"],cwd=HOME,stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,text=True,encoding="utf8",env={**os.environ,"NODE_NO_WARNINGS":"1"})
                self.worker.stdin.write(json.dumps(payload,ensure_ascii=True)+"\n")
                self.worker.stdin.flush()
                line=self.worker.stdout.readline()
                if not line:
                    raise RuntimeError("Pi worker ended before response; charged slot retained")
                row=json.loads(line)
                write(res,row)
            if row.get("httpStatus")==200 and row.get("stop")!="error":
                return decode(row.get("output",""))
        return None


def record(label,obj):
    file=ROOT/"events"/(label+".json")
    if file.exists():
        assert read(file)==obj,label
    else:
        write(file,obj)
    return obj


def execute(pi,label,policy,contract,files,calculator=True):
    envelope=GUIDE if calculator else "Return the requested JSON artifact directly, using numeric values."
    raw=pi.request(label,policy["task"],contract+"\n"+envelope+"\n"+json.dumps(files,ensure_ascii=False))
    if calculator:
        artifact,expr,witnesses,errors=materialize(raw,files)
    else:
        artifact,expr,witnesses,errors=raw,{},{},[]
    return dict(artifact=artifact,expressions=expr,witnesses=witnesses,errors=errors,
                passed=verdict(artifact,witnesses,errors,policy["checks"]),policy=policy_id(policy),raw=raw)


def delivery(pi,label,name,policy,calculator=True):
    folder=(HOME/"evidence/flow-20261121" if name.startswith("D0") else ROOT)/"samples"/name
    files={f:(folder/f).read_text(encoding="utf8") for f in ("solver.log","samples.csv")}
    expected=reference(files["solver.log"],files["samples.csv"],"dye")
    contract=read(ROOT/"protocol.json").get("delivery_contract",CONTRACT)
    result=execute(pi,label,policy,contract,files,calculator)
    obj=result["artifact"] if isinstance(result["artifact"],dict) else {}
    fields=dict(decision=obj.get("decision")==expected["decision"],
                amount=type(obj.get("amount")) in (int,float) and abs(obj["amount"]-expected["amount"])<=.010000001,
                evidence=isinstance(obj.get("evidence"),list) and sorted(obj["evidence"])==sorted(files))
    return record(label,dict(sample=name,files=files,expected=expected,fields=fields,success=all(fields.values()),**result))


def qualification(policy):
    cases=[(20,{"/amount":20},[],True),(7,{"/amount":7},[],True),(4,{},[],True),
           (15,{"/amount":20},[],False),(17,{"/amount":7},[],False),(18,{"/amount":18},[],False),
           (None,{},[["/amount","ValueError"]],False)]
    wrong_accept=wrong_reject=0
    for n,w,e,correct in cases:
        passed=verdict({"amount":n},w,e,policy["checks"])
        wrong_accept+=passed and not correct
        wrong_reject+=correct and not passed
    return [wrong_accept,wrong_reject]


def valid(p):
    return isinstance(p,dict) and set(p)==set(BASE) and all(isinstance(p[k],str) and p[k].strip() and
        len(p[k].encode())<=1100 for k in ("task","improve")) and isinstance(p["checks"],list) and bool(p["checks"]) and all(
        isinstance(k,str) and k in CHECKS for k in p["checks"]) and len(set(p["checks"]))==len(p["checks"])


def decision(pairs,old,new):
    before,after=qualification(old),qualification(new)
    keep=all(not ok or c["fields"][k] for p,c in pairs for k,ok in p["fields"].items())
    def delivered(row):
        return row["success"] and row["passed"]
    keep=keep and all(not delivered(p) or delivered(c) for p,c in pairs)
    gain=any(not ok and c["fields"][k] for p,c in pairs for k,ok in p["fields"].items())
    gain=gain or any(not delivered(p) and delivered(c) for p,c in pairs) or any(a<b for a,b in zip(after,before))
    if not keep or any(a>b for a,b in zip(after,before)):
        return False,"regression"
    return (True,"gain with retention") if gain else (False,"no qualifying gain")


def development():
    plan=read(ROOT/"protocol.json")
    for name,h in plan["hashes"].items():
        assert sha(ROOT/name)==h
    pi=Pi("dev")
    try:
        for i,s in enumerate(("D01","D02")):
            for calc in ((False,True) if i==0 else (True,False)):
                delivery(pi,f"pilot-{s}-{int(calc)}",s,BASE,calc)
        deployed={}
        for track,rounds in plan["tracks"].items():
            current=BASE
            previous=None
            for r,(dev,*gates) in enumerate(rounds,1):
                key=f"{track}-{r}"
                d=delivery(pi,key+"-development",dev,current)
                feedback={k:d[k] for k in ("files","artifact","errors","fields","expected","passed","expressions","witnesses")}
                prompt=("You are updating your own persistent policy for later clean-water engineering jobs. "
                    "Use your audited experience and your own judgment to propose a successor. You can change task-time behavior "
                    "(instructions about arithmetic tools, evidence and witnesses), future proposal instructions, and acceptance checks. "
                    "Return exactly {task:string, improve:string, checks:string[]} with each string instruction <=1100 UTF-8 bytes. "
                    "Allowed checks: object (object exists), resolved (nonempty and no expression errors), consistent (all supplied witnesses agree), "
                    "covered (all numeric leaves have agreeing witnesses). A blind reviewer tests retention, accuracy and wrongful acceptance/rejection. "
                    "You can abstain. Calculator and handoff interface: "+GUIDE+"\n"+json.dumps(dict(parent=current,development=feedback,prior=previous),ensure_ascii=False))
                candidate=pi.request(key+"-proposal",current["improve"],prompt)
                pairs=[]
                accept=False
                if not valid(candidate):
                    reason="invalid or unavailable proposal"
                elif candidate==current:
                    reason="unchanged proposal"
                else:
                    for j,s in enumerate(gates):
                        arms=[("parent",current),("child",candidate)]
                        if j:
                            arms.reverse()
                        pair={arm:delivery(pi,key+"-"+s+"-"+arm,s,p) for arm,p in arms}
                        pairs.append((pair["parent"],pair["child"]))
                    accept,reason=decision(pairs,current,candidate)
                previous=dict(round=r,parent=policy_id(current),candidate=candidate,accepted=accept,reason=reason,
                    qualification_before=qualification(current),qualification_after=qualification(candidate) if valid(candidate) else None,
                    paired=[{arm:{k:row[k] for k in ("sample","fields","success","passed","errors")} for arm,row in
                             zip(("parent","child"),pair)} for pair in pairs])
                record(key+"-decision",previous)
                if accept:
                    current=candidate
            deployed[track]=current
        record("deployment",{"base":BASE,**deployed})
    finally:
        pi.close()


if __name__=="__main__":
    if sys.argv[1:]==["freeze"]:
        freeze()
    elif sys.argv[1:]==["develop"]:
        development()
    else:
        raise SystemExit("use freeze or develop")
