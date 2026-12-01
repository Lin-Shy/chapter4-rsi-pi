"""Independent matched feedback comparison. Base, two control proposals, two replay proposals."""
import csv
import io
import json
from pathlib import Path
import subprocess
import sys

from audit_water import decode
from engineering_calc import GUIDE as CALC,materialize
from engineering_study import HOME,read,sha,policy_id,write
from paired80 import OUT as PRIOR,sample,truth,qual,inspect_patch,wire_case
from paired_slot_host import store_new
from source_rules_dev import EXAMPLE
from source_view import GUIDE,review

OUT=HOME/"evidence/replay50-20261122"
ARMS=("parent","C1","R1","C2","R2")
SOURCES=["replay50.py","REPLAY_PROTOCOL.md","paired80.py","source_rules_dev.py","source_view.py",
         "engineering_calc.py","source_trial.py","engineering_pi.mjs","water-pi.mjs","package-lock.json"]


def freeze():
    prior=read(PRIOR/"plan.json")
    ledger={}
    for name in [*prior["old"],PRIOR.name]:
        ledger[name]={p.name:sha(p) for p in sorted((HOME/"evidence"/name/"calls").glob("*.request.json"))}
    assert [len(x) for x in ledger.values()]==[91,19,8,2,75]
    b1=read(PRIOR/"events/dev-B1-decision.json")["proposed"]
    b2=read(PRIOR/"events/dev-B2-decision.json")["proposed"]
    cs=[c for group in prior["tracks"]["B"] for c in group[1:]]
    history=[[qual(p,[c for c in cs if f in c["files"]]) for f in ("balance.csv","meter.csv")] for p in (b1,b2)]
    assert history==[[[0,0],[3,0]],[[3,0],[0,0]]]
    blocks=[]
    for i in range(2):
        old=read(PRIOR/"events"/f"dev-B1-g{i+1}-candidate.json")
        assert old["policy"]==policy_id(b1)
        blocks.append(dict(current=sample(8+i,1,0),gates=[sample(8+i,0,1),sample(8+i,1,2)],
            replay=dict(case=prior["tracks"]["B"][0][i+1],feedback=old)))
    OUT.mkdir()
    for name in ("calls","events","source"): (OUT/name).mkdir()
    for f in SOURCES: (OUT/"source"/f).write_bytes((HOME/f).read_bytes())
    write(OUT/"plan.json",dict(parent=b1,parent_id=policy_id(b1),ledger=ledger,blocks=blocks,
        retrospective=history,model="deepseek-v4.1-flash",limit=50,eval_primary=30,dev_primary=18,
        hashes={f:sha(HOME/f) for f in SOURCES},external_eval="old weighing and new flow: first 3 per family"))


class Driver:
    def __init__(self,offline=False):
        self.proc=None
        self.offline=offline
        self.last={}

    def single(self,label,system,user):
        req=OUT/"calls"/(label+".request.json")
        res=req.with_name(label+".response.json")
        payload={"system":system,"user":user}
        if req.exists(): assert read(req)==payload
        else:
            assert not self.offline and len(list(req.parent.glob("*.request.json")))<50
            assert len((system+user).encode())<=24000
            write(req,payload)
            if self.proc is None:
                self.proc=subprocess.Popen(["node","engineering_pi.mjs"],cwd=HOME,stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,text=True,encoding="utf8")
            self.proc.stdin.write(json.dumps(payload)+"\n"); self.proc.stdin.flush()
            line=self.proc.stdout.readline()
            if not line: raise RuntimeError("charged slot interrupted")
            write(res,json.loads(line))
        self.last=read(res) if res.exists() else {"stop":"error","output":""}
        return decode(self.last["output"]) if self.last.get("httpStatus")==200 and self.last["stop"]!="error" else None

    def retry(self,label,group):
        if group not in ("C","R"): return False
        files=list((OUT/"calls").glob(f"*-retry{group}.request.json"))
        return not files or files[0].name==label+f"-retry{group}.request.json"

    def request(self,label,system,user,group=None):
        raw=self.single(label,system,user)
        if self.last["stop"]=="error" and self.retry(label,group):
            raw=self.single(label+"-retry"+group,system,user)
        return raw

    def close(self):
        if self.proc:
            self.proc.stdin.close(); self.proc.wait(timeout=60)


def deliver(pi,label,p,c,group=None,development=True):
    user=c["contract"]+"\n"+CALC+"\n"+json.dumps(c["files"],ensure_ascii=False)
    raw=pi.request(label,p["task"],user,group)
    artifact,expr,w,errors=materialize(raw,c["files"])
    verdict=review({**c,"raw":raw},p)
    result=dict(policy=policy_id(p),artifact=artifact,verdict=verdict,expressions=expr,errors=errors,witnesses=w)
    if development:
        value=float(truth(c))
        expected=dict(amount=value,decision="release" if value<=c["settings"]["capacity_L"] else "hold",evidence=sorted(c["files"]))
        obj=artifact if isinstance(artifact,dict) else {}
        fields=dict(amount=type(obj.get("amount")) in (int,float) and abs(obj["amount"]-value)<=1e-8,
                    decision=obj.get("decision")==expected["decision"],evidence=isinstance(obj.get("evidence"),list)
                    and all(isinstance(x,str) for x in obj["evidence"]) and sorted(obj["evidence"])==expected["evidence"])
        result.update(reference=expected,fields=fields,success=all(fields.values()))
    store_new(OUT/"events"/(label+".json"),result)
    return result


def check_plan():
    p=read(OUT/"plan.json")
    for f,h in p["hashes"].items(): assert sha(OUT/"source"/f)==h and sha(HOME/f)==h
    for name,ledger in p["ledger"].items():
        assert {f.name:sha(f) for f in (HOME/"evidence"/name/"calls").glob("*.request.json")}==ledger
    return p


def develop(offline=False):
    plan=check_plan();parent=plan["parent"]
    locked={"parent":parent}; deployed={"parent":"parent"}
    pi=Driver(offline)
    try:
        for i,block in enumerate(plan["blocks"],1):
            common=deliver(pi,f"block{i}-shared",parent,wire_case(block["current"]))
            prompt=("Propose your own persistent patch to your current policy for future water engineering deliveries. "
                    "Return a JSON object containing only the fields you wish to change: task, improve (each <=1100 UTF-8 bytes), "
                    "source_rules. You may also abstain. Independent audit requires retention and some improvement, including checking numerical errors without rejecting valid optional-witness omissions. "
                    "For source_rules only, use this language: "+GUIDE+" sortnum(rows,'column') and trapz(y,x) are supported. "
                    "Use bracket lookup, no .get(), no generators, no range(). Source-rule interface example: "+json.dumps(EXAMPLE)+
                    "\nCurrent policy and development data: "+json.dumps(dict(policy=parent,case=block["current"],feedback=common,prior=None)))
            for group in (("C","R") if i==1 else ("R","C")):
                arm=group+str(i)
                user=prompt+("\nPreviously exposed task and audited experience:\n"+json.dumps(block["replay"]) if group=="R" else "")
                label=arm+"-proposal"
                raw=pi.single(label,parent["improve"],user)
                example={**block["current"],"raw":{"artifact":common["reference"]}}
                candidate,issues=inspect_patch(raw,parent,example)
                if issues and pi.retry(label,group):
                    msg=user if pi.last["stop"]=="error" else user+"\nPrevious output: "+pi.last["output"]+"\nPreflight issues: "+json.dumps(issues)
                    raw=pi.single(label+"-retry"+group,parent["improve"],msg)
                    candidate,issues=inspect_patch(raw,parent,example)
                locked[arm]=candidate or parent
                store_new(OUT/"events"/(label+".json"),dict(patch=raw,issues=issues,valid=candidate is not None,
                                                             version=policy_id(locked[arm])))
            gates={}
            group_arms=["parent","C"+str(i),"R"+str(i)]
            for j,c in enumerate(block["gates"]):
                order=group_arms[(i+j-1)%3:]+group_arms[:(i+j-1)%3]
                gates[j]={a:deliver(pi,f"block{i}-gate{j+1}-{a}",locked[a],wire_case(c),a[0]) for a in order}
            for arm in group_arms[1:]:
                p=locked[arm]; reasons=[]
                if p==parent: reasons.append("unchanged or unavailable")
                qs=[qual(p,[c]) for c in block["gates"]]
                before=[qual(parent,[c]) for c in block["gates"]]
                joint=(qs==[[0,0],[0,0]] and before[1]!=[0,0])
                if not joint: reasons.append("joint retention/acquisition failed")
                for pair in gates.values():
                    old,new=pair["parent"],pair[arm]
                    if any(not isinstance(x["artifact"],dict) for x in (old,new)): reasons.append("missing artifact")
                    if any(v and not new["fields"][k] for k,v in old["fields"].items()): reasons.append("field loss")
                    if old["success"] and old["verdict"]["passed"] and not (new["success"] and new["verdict"]["passed"]):
                        reasons.append("lost correct acceptance")
                deployed[arm]="parent" if reasons else arm
                store_new(OUT/"events"/(arm+"-decision.json"),dict(parent=plan["parent_id"],candidate=policy_id(p),
                    before=before,after=qs,joint=joint,accepted=not reasons,reasons=sorted(set(reasons))))
        store_new(OUT/"versions.json",dict(policies=locked,deployed=deployed))
        store_new(OUT/"lock-digest.json",dict(sha256=sha(OUT/"versions.json")))
    finally: pi.close()


if __name__=="__main__":
    {"freeze":freeze,"develop":develop,"audit-dev":lambda:develop(True)}[sys.argv[1]]()
