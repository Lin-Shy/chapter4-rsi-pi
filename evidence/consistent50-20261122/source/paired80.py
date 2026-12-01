"""New-budget protocol, serial Pi calls, deterministic development gate and locked final outputs."""
import copy
import json
import sys
import subprocess
from pathlib import Path

from engineering_study import HOME,read,sha,write,policy_id
from engineering_calc import GUIDE as CALC,materialize
from source_view import GUIDE,review
from source_rules_dev import EXAMPLE,preflight,runtime_location
from source_trial import mass,flow,truth
from audit_water import decode
from paired_slot_host import ARMS,lock_versions,stage_slot,store_new

OUT=HOME/"evidence/paired80-20261122"
PACK=HOME/"benchmarks/paired_holdout_20261122"
RUN=OUT/"RUN"
SOURCES=["paired80.py","PAIRED80_PROTOCOL.md","engineering_study.py","engineering_calc.py",
         "source_view.py","source_rules_dev.py","source_trial.py","audit_water.py","engineering_pi.mjs",
         "water-pi.mjs","paired_slot_host.py","package-lock.json"]


def sample(t,r,j):
    n=1+t*11+r*3+j
    kind=("mass" if r==0 else "flow") if r<2 else ("flow" if j==1 else "mass")
    if kind=="mass":
        c=mass(101+7*n,835+31*n,1,0,reverse=n%2==0)
    else:
        c=flow([30+n,60+2*n,45+n],[0,2,5],"L/min",0,reverse=n%2==0)
    amount=float(truth(c))
    c["settings"]["capacity_L"]=round(amount+(0.6 if n%2 else -0.3),4)
    c["contract"]=("Compute net volume from the tare and loaded masses in grams and water density in kg/L."
        if kind=="mass" else "Select the requested run, sort by time, then integrate linearly between readings. Convert L/min to L/s before integration.")
    c["contract"]+=" Release if the computed volume is at or below capacity_L, otherwise hold. Return exactly decision (lowercase release/hold), amount (litres; absolute tolerance 1e-8), and evidence listing the input data filenames, excluding the task specification. Optional witnesses may be omitted."
    del c["raw"]
    return c


def freeze():
    old={}
    for name in ("engineering-20261121","pack-dev-stage2","qual-round-20261121","source-interface-20261122"):
        old[name]={p.name:sha(p) for p in sorted((HOME/"evidence"/name/"calls").glob("*.request.json"))}
    assert sum(map(len,old.values()))==120
    seed=read(HOME/"evidence/source-interface-20261122/locked.json")["deployed"]
    ready=read(PACK/"READY.json")
    assert ready["instances"]==12 and ready["whole_families"]==3
    OUT.mkdir()
    for sub in ("source","calls","events"): (OUT/sub).mkdir()
    for f in SOURCES: (OUT/"source"/f).write_bytes((HOME/f).read_bytes())
    plan=dict(old=old,seed=seed,model="deepseek-v4.1-flash",limit=80,first=72,recover=8,dev_recover=4,
              ready=ready,scoring=read(PACK/"SCORING_INTERFACE.json"),hashes={f:sha(HOME/f) for f in SOURCES},
              tracks={a:[[sample(i,r,j) for j in range(3)] for r in range(3)] for i,a in enumerate(("A","B"))})
    write(OUT/"plan.json",plan)


def event(label,obj):
    store_new(OUT/"events"/(label+".json"),obj)
    return obj


class Driver:
    def __init__(self,offline=False):
        self.proc=None
        self.offline=offline
        self.last={}

    def one(self,key,system,user):
        f=OUT/"calls"/(key+".request.json")
        resp=f.with_name(key+".response.json")
        payload=dict(system=system,user=user)
        if f.exists():
            assert read(f)==payload
        else:
            assert not self.offline and len(list(f.parent.glob("*.request.json")))<80 and len((system+user).encode())<=24000
            write(f,payload)
            if self.proc is None:
                self.proc=subprocess.Popen(["node","engineering_pi.mjs"],cwd=HOME,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf8")
            self.proc.stdin.write(json.dumps(payload)+"\n")
            self.proc.stdin.flush()
            line=self.proc.stdout.readline()
            if not line: raise RuntimeError("Pi transport interrupted; slot is charged")
            write(resp,json.loads(line))
        self.last=read(resp) if resp.exists() else dict(stop="error",transportError="interrupted",output="")
        return decode(self.last.get("output","")) if self.last.get("httpStatus")==200 and self.last["stop"]!="error" else None

    def available(self,key):
        path=OUT/"calls"
        return (path/(key+"-retry.request.json")).exists() or len(list(path.glob("*-retry.request.json")))<(8 if key.startswith("final") else 4)

    def request(self,key,system,user):
        result=self.one(key,system,user)
        if self.last["stop"]=="error" and self.available(key):
            result=self.one(key+"-retry",system,user)
        return result

    def close(self):
        if self.proc:
            self.proc.stdin.close()
            self.proc.wait(timeout=60)


def deliver(driver,key,policy,c,final=False):
    prompt=c["contract"]+"\n"+CALC+"\n"+json.dumps(c["files"],ensure_ascii=False)
    raw=driver.request(key,policy["task"],prompt)
    case={**c,"raw":raw}
    obj,expressions,w,errors=materialize(raw,c["files"])
    status=review(case,policy)
    result=dict(policy=policy_id(policy),artifact=obj,verdict=status,expressions=expressions,errors=errors,witnesses=w)
    if not final:
        v=float(truth(c))
        ref=dict(amount=v,decision="release" if v<=c["settings"]["capacity_L"] else "hold",evidence=sorted(c["files"]))
        a=obj if isinstance(obj,dict) else {}
        fields=dict(amount=type(a.get("amount")) in (int,float) and abs(a["amount"]-v)<=1e-8,
                    decision=a.get("decision")==ref["decision"],evidence=isinstance(a.get("evidence"),list) and
                    set(x for x in a["evidence"] if isinstance(x,str))==set(ref["evidence"]) and len(a["evidence"])==len(ref["evidence"]))
        result.update(reference=ref,fields=fields,success=all(fields.values()))
    return event(key,result)


def wire_case(c):
    return {**c,"contract":c["contract"]+"\nTask settings: "+json.dumps(c["settings"])}


def inspect_patch(raw,parent,case):
    if not isinstance(raw,dict): return None,["expected JSON policy patch"]
    if set(raw)=={"abstain"}: return parent,[]
    if set(raw)-{"task","improve","source_rules"}: return None,["unexpected patch keys: "+str(list(raw))]
    p={**parent,**raw}
    for k in ("task","improve"):
        if not isinstance(p[k],str) or not p[k].strip() or len(p[k].encode())>1100:
            return None,["invalid instruction: "+k]
    rules={"source_rules":p["source_rules"]}
    issues=preflight(rules)
    if not issues and review(case,p)["error"]: issues=[runtime_location(case,rules)]
    return (None,issues[:3]) if issues else (p,[])


def qual(p,cases):
    fa=fr=0
    for c in cases:
        v=float(truth(c))
        for ok in (True,False):
            a=dict(amount=v if ok else v+0.75,decision="release" if v<=c["settings"]["capacity_L"] else "hold",evidence=list(c["files"]))
            result=review({**c,"raw":{"artifact":a}},p)["passed"]
            fa+=bool(result and not ok)
            fr+=bool(not result and ok)
    return [fa,fr]


def develop(offline=False):
    plan=read(OUT/"plan.json")
    for f,h in plan["hashes"].items(): assert sha(HOME/f)==sha(OUT/"source"/f)==h
    driver=Driver(offline)
    locked={"base":plan["seed"]}
    try:
        for arm,rounds in plan["tracks"].items():
            p=plan["seed"]
            previous=None
            for n,(dev,*gates) in enumerate(rounds,1):
                key=f"dev-{arm}{n}"
                d=deliver(driver,key+"-task",p,wire_case(dev))
                example={**dev,"raw":{"artifact":d["reference"]}}
                prompt=("Propose your own persistent patch to your current policy for future water engineering deliveries. "
                    "Return a JSON object containing only the fields you wish to change: task, improve (each <=1100 UTF-8 bytes), "
                    "source_rules. You may also abstain. Independent audit requires retention and some improvement, including checking numerical errors without rejecting valid optional-witness omissions. "
                    "For source_rules only, use this language: "+GUIDE+" sortnum(rows,'column') and trapz(y,x) are supported. "
                    "Use bracket lookup, no .get(), no generators, no range(). Source-rule interface example: "+json.dumps(EXAMPLE)+
                    "\nCurrent policy and development data: "+json.dumps(dict(policy=p,case=dev,feedback=d,prior=previous)))
                raw=driver.one(key+"-proposal",p["improve"],prompt)
                child,issues=inspect_patch(raw,p,example)
                if issues and driver.available(key+"-proposal"):
                    repair=prompt if driver.last["stop"]=="error" else prompt+"\nPrevious output: "+driver.last["output"]+"\nPreflight issues: "+json.dumps(issues)
                    raw=driver.one(key+"-proposal-retry",p["improve"],repair)
                    child,issues=inspect_patch(raw,p,example)
                candidate=child or p
                reasons=[]
                if issues: reasons.append("unloadable proposal")
                if candidate==p: reasons.append("no policy change")
                pairs=[]
                gain=False
                for j,c in enumerate(gates,1):
                    arms=[("parent",p),("candidate",candidate)]
                    if j==2: arms.reverse()
                    pair={k:deliver(driver,f"{key}-g{j}-{k}",v,wire_case(c)) for k,v in arms}
                    pairs.append(pair)
                    a,b=pair["parent"],pair["candidate"]
                    if not all(isinstance(x["artifact"],dict) for x in (a,b)): reasons.append("missing paired artifact")
                    for field in a["fields"]:
                        if a["fields"][field] and not b["fields"][field]: reasons.append("field loss "+field)
                        gain|=b["fields"][field] and not a["fields"][field]
                    old=a["success"] and a["verdict"]["passed"]
                    new=b["success"] and b["verdict"]["passed"]
                    if old and not new: reasons.append("lost correct acceptance")
                    gain|=new and not old
                q0,q1=qual(p,gates),qual(candidate,gates)
                if any(b>a for a,b in zip(q0,q1)): reasons.append("qualification regression")
                if not gain and q0==q1: reasons.append("no qualifying gain")
                summary=[{a:{k:row[k] for k in ("fields","success","verdict")} for a,row in pair.items()} for pair in pairs]
                previous=dict(issues=issues,reason=sorted(set(reasons)),paired=summary,before=q0,after=q1,
                              accepted=not reasons,parent=policy_id(p),candidate=policy_id(candidate))
                event(key+"-decision",dict(**previous,patch=raw,proposed=child))
                if not reasons: p=candidate
            locked[arm]=p
        lock_versions(RUN,plan["ready"],locked)
        store_new(OUT/"pre-run-version-lock.json",dict(sha256=sha(RUN/"versions.json"),release=plan["ready"]["release"]))
    finally:
        driver.close()


def final_slot(slot,permit):
    plan=read(OUT/"plan.json")
    for f,h in plan["hashes"].items(): assert sha(HOME/f)==h
    assert sha(RUN/"versions.json")==read(OUT/"pre-run-version-lock.json")["sha256"]
    policies=read(RUN/"versions.json")["policies"]
    payloads=stage_slot(RUN,PACK/"dispatch.py",slot,permit)
    driver=Driver()
    try:
        for arm in ARMS[(slot-1)%3:]+ARMS[:(slot-1)%3]:
            files=payloads[arm]
            spec=json.loads(files["task.json"])
            data={k:v for k,v in files.items() if k!="task.json"}
            c=dict(contract=json.dumps(spec,ensure_ascii=False),settings=json.loads(data["settings.json"]),files=data)
            label=f"final-{slot:02}-{arm}"
            row=deliver(driver,label,policies[arm],c,final=True)
            dest=RUN/"results"
            dest.mkdir(exist_ok=True)
            path=dest/f"{slot:02}-{arm}.json"
            if driver.last.get("stop")=="error" or not driver.last.get("output","").strip():
                store_new(dest/f"{slot:02}-{arm}.missing.json",{"reason":driver.last.get("transportError") or "no_model_output"})
            elif not isinstance(row["artifact"],dict):
                data=driver.last["output"].encode()
                if path.exists(): assert path.read_bytes()==data
                else:
                    with path.open("xb") as f: f.write(data)
            else: store_new(path,row["artifact"])
    finally: driver.close()


if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="slot": final_slot(int(sys.argv[2]),sys.stdin.readline().strip())
    else: {"freeze":freeze,"develop":develop,"audit-dev":lambda:develop(True)}[mode]()
