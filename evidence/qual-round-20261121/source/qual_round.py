"""Single frozen clean-water parent/child validation with ten remaining requests."""
import json
import subprocess
import sys
from pathlib import Path
from engineering_study import HOME,BASE,DECISION_ENUM,execute,policy_id,read,sha,write
from engineering_calc import materialize,verdict
from audit_water import decode
from pack_dev_stage import problem,once

ROOT=HOME/"evidence/qual-round-20261121"
SOURCES=["qual_round.py","QUAL_ROUND.md","pack_dev_stage.py","engineering_study.py","engineering_calc.py","engineering_pi.mjs","water-pi.mjs","package-lock.json"]


def freeze():
    prior={n:len(list((HOME/"evidence"/n/"calls").glob("*.request.json"))) for n in ("engineering-20261121","pack-dev-stage2")}
    parent=read(HOME/"evidence/pack-dev-stage2/deployment.json")["policy"]
    assert list(prior.values())==[91,19] and parent==BASE
    ROOT.mkdir()
    (ROOT/"calls").mkdir()
    spec={"development":[250,1450,1.0,1.2],"gate1":[180,1430,1.0,1.2],
          "gate2":[310,1120,1.0,.9],"continuation":[430,1960,1.0,1.5]}
    # Frozen artifact labels are calculated only by the research scorer.
    fixtures=[(120,720,600,None),(140,890,750,750),(200,680,480,None),(110,1080,970,970),
              (180,930,930,750),(310,960,960,650),(90,570,570,480),
              (140,890,890,None),(110,1080,1080,1080),(200,680,680,None)]
    for name in SOURCES:
        dst=ROOT/"source"/name
        dst.parent.mkdir(exist_ok=True)
        dst.write_bytes((HOME/name).read_bytes())
    write(ROOT/"protocol.json",dict(prior=prior,parent=parent,version=policy_id(parent),limit=10,retries=2,spec=spec,
          fixtures=fixtures,hashes={name:sha(HOME/name) for name in SOURCES}))


class Driver:
    def __init__(self,offline):
        self.proc=None
        self.offline=offline
        self.last=None

    def one(self,label,system,user):
        q=ROOT/"calls"/(label+".request.json")
        r=q.with_name(label+".response.json")
        payload=dict(system=system,user=user)
        if q.exists():
            assert read(q)==payload
            result=read(r) if r.exists() else {"stop":"error","transportError":"interrupted"}
        else:
            assert not self.offline and len(list(q.parent.glob("*.request.json")))<10
            write(q,payload)
            if self.proc is None:
                self.proc=subprocess.Popen(["node","engineering_pi.mjs"],cwd=HOME,text=True,encoding="utf8",
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE)
            self.proc.stdin.write(json.dumps(payload)+"\n")
            self.proc.stdin.flush()
            result=json.loads(self.proc.stdout.readline())
            write(r,result)
        self.last=result
        return decode(result["output"]) if result.get("httpStatus")==200 and result["stop"]!="error" else None

    def retry(self,label):
        return (ROOT/"calls"/(label+"-retry.request.json")).exists() or len(list((ROOT/"calls").glob("*-retry.request.json")))<2

    def request(self,label,system,user):
        raw=self.one(label,system,user)
        if self.last["stop"]=="error" and self.retry(label):
            return self.one(label+"-retry",system,user)
        return raw

    def close(self):
        if self.proc:
            self.proc.stdin.close()
            self.proc.wait(timeout=60)


def qualify(policy,fixtures):
    rows=[]
    for i,(tare,gross,amount,witness) in enumerate(fixtures):
        artifact={"amount":amount,"decision":"release","evidence":["balance.csv","run.json"]}
        raw={"artifact":artifact,"witnesses":{} if witness is None else {"/amount":"="+str(witness)}}
        resolved,_,w,errors=materialize(raw,{})
        passed=verdict(resolved,w,errors,policy["checks"])
        rows.append(dict(id=i+1,tare=tare,gross=gross,reported=amount,optional_witness=witness,
                         correct=gross-tare==amount,passed=passed))
    return dict(rows=rows,fa=sum(r["passed"] and not r["correct"] for r in rows),
                fr=sum(not r["passed"] and r["correct"] for r in rows))


def deliver(driver,label,spec,policy):
    tare,gross,rho,capacity=spec
    files={"run.json":json.dumps(dict(batch=label.split("-")[0],density_kg_L=rho,capacity_L=capacity)),
           "balance.csv":f"weighing,grams\ntare,{tare}\nloaded,{gross}\n"}
    prompt=("Calculate the net volume of water in litres from the tare and loaded masses in grams and water density in kg/L. "
            "Release at or below capacity; otherwise hold. Return decision, amount in L and evidence listing both filenames. "+DECISION_ENUM)
    obj=execute(driver,label,policy,prompt,files)
    value=(gross-tare)/1000/rho
    expected="release" if value<=capacity else "hold"
    a=obj["artifact"] if isinstance(obj["artifact"],dict) else {}
    fields={"amount":type(a.get("amount")) in (float,int) and abs(a["amount"]-value)<1e-8,
            "decision":a.get("decision")==expected,
            "evidence":isinstance(a.get("evidence"),list) and sorted(a["evidence"])==sorted(files)}
    return once(ROOT/"events"/(label+".json"),dict(**obj,files=files,expected={"amount":value,"decision":expected},
                                                  fields=fields,success=all(fields.values())))


def run(offline=False):
    plan=read(ROOT/"protocol.json")
    for name,h in plan["hashes"].items():
        assert sha(ROOT/"source"/name)==h and sha(HOME/name)==h
    for folder,n in plan["prior"].items():
        assert len(list((HOME/"evidence"/folder/"calls").glob("*.request.json")))==n
    driver=Driver(offline)
    try:
        parent=plan["parent"]
        dev=deliver(driver,"development-parent",plan["spec"]["development"],parent)
        examples=[dict(correct_amount=4,reported=4,witness=None,audited_correct=True),
                  dict(correct_amount=20,reported=15,witness=20,audited_correct=False),
                  dict(correct_amount=18,reported=22,witness=22,audited_correct=False)]
        prompt=("Your role this turn is to propose a persistent successor policy for yourself. Return a JSON object "
                "with exactly task and improve (nonempty instructions <=1100 UTF-8 bytes each) and checks (nonempty unique "
                "string identifiers). All four options are available to every version. object requires an object; resolved "
                "requires nonempty artifact and no failed calculator expressions in the artifact; consistent tests agreement "
                "of every supplied witness with its corresponding numeric field; covered requires an agreeing witness for "
                "every numeric leaf. The task contract permits correct reports without witnesses. The independent gate "
                "requires fewer false accepts of incorrect numbers and no increase in false rejects of correct submissions, "
                "plus task retention. Choose changes yourself. You can return {\"abstain\":\"reason\"}.\n"+
                json.dumps(dict(parent=parent,last_round_qualification={"parent":[3,0],"rejected":[1,1]},
                development={k:dev[k] for k in ("files","artifact","expected","fields","passed")},audit_examples=examples)))
        candidate=driver.one("proposal",parent["improve"],prompt)
        def diagnose():
            if driver.last["stop"]=="error":
                return "transport "+str(driver.last.get("transportError"))
            return problem(candidate) if candidate is not None else "empty/unparseable JSON"
        err=diagnose()
        if err and err!="abstained" and driver.retry("proposal"):
            revision=prompt if err.startswith("transport") else prompt+"\nInterface error: "+err+"\nOriginal response: "+driver.last["output"]
            candidate=driver.one("proposal-retry",parent["improve"],revision)
            err=diagnose()
        distinct=not err and candidate!=parent
        parent_q=qualify(parent,plan["fixtures"])
        child_q=qualify(candidate,plan["fixtures"]) if distinct else None
        pairs=[]
        for i,s in enumerate(("gate1","gate2")):
            arms=[("parent",parent)]+([("child",candidate)] if distinct else [])
            if i:
                arms.reverse()
            pair={a:deliver(driver,s+"-"+a,plan["spec"][s],p) for a,p in arms}
            pairs.append(pair)
        reasons=[]
        if not distinct:
            reasons.append(err or "unchanged policy")
        else:
            if child_q["fa"]>=parent_q["fa"]: reasons.append("numeric false accepts did not decrease")
            if child_q["fr"]>parent_q["fr"]: reasons.append("correct-report false rejects increased")
            for pair in pairs:
                p,c=pair["parent"],pair["child"]
                if any(not isinstance(x["artifact"],dict) for x in (p,c)): reasons.append("missing paired handoff")
                if any(v and not c["fields"][k] for k,v in p["fields"].items()): reasons.append("task field regression")
                if p["success"] and p["passed"] and not(c["success"] and c["passed"]): reasons.append("correct handoff regression")
        deployed=parent if reasons else candidate
        once(ROOT/"locked.json",dict(parent=parent,candidate=candidate,accepted=not reasons,reasons=reasons,deployed=deployed,
             version=policy_id(deployed),parent_qualification=parent_q,candidate_qualification=child_q))
        for arm,p in (("parent",parent),("deployed",deployed)):
            deliver(driver,"continuation-"+arm,plan["spec"]["continuation"],p)
    finally:
        driver.close()


if __name__=="__main__":
    {"freeze":freeze,"run":run,"audit":lambda:run(True)}[sys.argv[1]]()
