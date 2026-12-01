"""Fixed two-stage execution with two sequential policy update opportunities."""
import json
import sys

import replay50 as host
from engineering_study import HOME, read, sha, policy_id
from execution_feedback_v3 import execute_two_stage, execution_feedback
from engineering_calc import GUIDE
from paired80 import sample, truth, inspect_patch
from paired_slot_host import store_new
from source_view import review

OUT = HOME/"evidence/trajectories100-20261122"
PACK = HOME/"benchmarks/trajectories_20261122"
ARMS = ("parent", "A1", "A2", "B1", "B2")
SOURCES = ("trajectories_study.py","TRAJECTORIES_PROTOCOL.md","execution_feedback_v3.py","execution_feedback_v2.py","regress_consistent.py","replay50.py",
           "paired80.py","engineering_study.py","engineering_calc.py","source_view.py",
           "source_trial.py","source_rules_dev.py","engineering_pi.mjs","water-pi.mjs","package-lock.json")



class Driver(host.Driver):
    def single(self,label,system,user):
        group=label.split("-")[0]
        ledger=group if group in ("A","B") else "evaluation"
        host.OUT=OUT/ledger
        req=host.OUT/"calls"/(label+".request.json")
        if not req.exists():
            assert len(list(OUT.glob("*/calls/*.request.json")))<100
        return super().single(label,system,user)


def freeze():
    parent = read(HOME/"evidence/replay50-20261122/versions.json")["policies"]["R2"]
    rounds = [dict(current=sample(31,1,0),gates=[sample(32,0,1),sample(32,1,2)]),
              dict(current=sample(33,0,0),gates=[sample(34,0,1),sample(34,1,2)])]
    OUT.mkdir(exist_ok=True)
    for sub in ("A/calls","B/calls","evaluation/calls","events","source"):
        (OUT/sub).mkdir(parents=True,exist_ok=True)
    for name in SOURCES:
        path=OUT/"source"/name
        if not path.exists():
            path.write_bytes((HOME/name).read_bytes())
        assert sha(path)==sha(HOME/name)
    store_new(OUT/"plan.json",dict(parent=parent,rounds=rounds,limit=100,
              expected_package=PACK.name,expected_tasks=4,expected_cases=8,
              hashes={f:sha(HOME/f) for f in SOURCES}))


def plan():
    p=read(OUT/"plan.json")
    assert all(sha(HOME/f)==sha(OUT/"source"/f)==h for f,h in p["hashes"].items())
    return p


def run_task(driver,label,policy,case,two_stage=True,development=True,previous=False):
    if two_stage:
        if previous:
            from execution_feedback_v2 import execute_two_stage as old_loop
            trace=old_loop(driver,label,policy,case)
        else:
            trace=execute_two_stage(driver,label,policy,case)
    else:
        user=case["contract"]+"\nTask settings: "+json.dumps(case["settings"])+"\n"+GUIDE+"\n"+json.dumps(case["files"])
        raw=driver.single(label+"-single",policy["task"],user)
        trace=dict(final=execution_feedback(case,raw))
    artifact=trace["final"]["resolved_artifact"]
    result=dict(policy=policy_id(policy),trace=trace,artifact=artifact)
    if development:
        value=float(truth(case))
        expected=dict(amount=value,decision="release" if value<=case["settings"]["capacity_L"] else "hold",
                      evidence=sorted(case["files"]))
        obj=artifact if isinstance(artifact,dict) else {}
        fields=dict(amount=type(obj.get("amount")) in (float,int) and abs(obj["amount"]-value)<=1e-8,
                    decision=obj.get("decision")==expected["decision"],evidence=obj.get("evidence")==expected["evidence"])
        result.update(reference=expected,fields=fields,success=all(fields.values()))
    store_new(OUT/"events"/(label+".json"),result)
    return result


def develop(offline=False):
    p=plan()
    host.OUT=OUT
    driver=Driver(offline)
    policies={"parent":p["parent"]}
    deployed={"parent":"parent"}
    try:
        for track in ("A","B"):
            active=p["parent"]
            for number,block in enumerate(p["rounds"],1):
                current=run_task(driver,f"{track}-round{number}-current",active,block["current"])
                prompt=("Propose a persistent JSON patch containing only task (nonempty <=1100 UTF-8 bytes), "
                        "or abstain. This instruction is reused for weighing and flow tasks in a fixed two-stage "
                        "execution loop: draft, calculator feedback, final artifact. Improve complete delivery "
                        "while retaining prior abilities. Source rules and improve remain fixed.\n"
                        +json.dumps(dict(policy=active,case=block["current"],execution=current)))
                raw=driver.single(f"{track}-round{number}-proposal",active["improve"],prompt)
                example={**block["current"],"raw":{"artifact":current["reference"]}}
                child,issues=inspect_patch(raw,active,example)
                if isinstance(raw,dict) and set(raw)-{"task","abstain"}:
                    child,issues=None,["Only task or abstain is allowed"]
                if issues:
                    raw=driver.single(f"{track}-round{number}-repair",active["improve"],prompt+"\n"+json.dumps(dict(previous=raw,issues=issues)))
                    child,issues=inspect_patch(raw,active,example)
                    if isinstance(raw,dict) and set(raw)-{"task","abstain"}:
                        child,issues=None,["Only task or abstain is allowed"]
                candidate=child or active
                gates=[]
                for j,case in enumerate(block["gates"]):
                    gates.append({name:run_task(driver,f"{track}-round{number}-gate{j}-{name}",policy,case)
                                  for name,policy in [("parent",active),("candidate",candidate)]})
                retain=all(not value or pair["candidate"]["fields"][key]
                           for pair in gates for key,value in pair["parent"]["fields"].items())
                gain=any(pair["candidate"]["success"] and not pair["parent"]["success"] for pair in gates)
                accepted=bool(child and candidate!=active and retain and gain)
                store_new(OUT/"events"/f"{track}-round{number}-decision.json",
                          dict(parent=active,candidate=candidate,patch=raw,issues=issues,retained=retain,gain=gain,accepted=accepted))
                arm=track+str(number)
                policies[arm]=candidate
                deployed[arm]=arm if accepted else ("parent" if active==p["parent"] else track+"1")
                if accepted:
                    active=candidate

        store_new(OUT/"versions.json",dict(policies=policies,deployed=deployed))
        store_new(OUT/"lock-digest.json",dict(sha256=sha(OUT/"versions.json")))
        store_new(OUT/"checkpoint-handoff.json",dict(versions_sha256=sha(OUT/"versions.json"),
                  plan_sha256=sha(OUT/"plan.json"),arms=list(ARMS),public_directory=str(OUT/"trajectories-public")))
    finally:
        driver.close()


def evaluate(offline=False):
    plan()
    host.OUT=OUT
    driver=Driver(offline)
    versions=read(OUT/"versions.json")
    ready=read(PACK/"READY.json")
    assert ready["frozen"] and ready["tasks"]==4 and ready["cases"]==8
    store_new(OUT/"evaluation-release.json",dict(ready_sha256=sha(PACK/"READY.json"),
              task_sha256=sha(OUT/"trajectories-public/tasks.json"),case_sha256=sha(OUT/"trajectories-public/cases.json")))
    lock=sha(OUT/"versions.json")
    assert lock==read(OUT/"lock-digest.json")["sha256"]==read(OUT/"handoff.json")["lock_sha256"]
    assert read(OUT/"handoff.json")["commitment_sha256"]==read(PACK/"READY.json")["commitment_sha256"]
    tasks,cases=read(OUT/"trajectories-public/tasks.json"),read(OUT/"trajectories-public/cases.json")
    assert len(tasks)==4 and len(cases)==8
    root=OUT/"trajectories-results"
    root.mkdir(exist_ok=True)
    seals={}
    try:
        for arm in ARMS:
            file=root/(arm+"-decisions.json")
            store_new(file,{k:review(c,versions["policies"][arm])["passed"] for k,c in cases.items()})
            seals[file.name]=sha(file)
        for i,(key,case) in enumerate(sorted(tasks.items())):
            for arm in ARMS[i%len(ARMS):]+ARMS[:i%len(ARMS)]:
                result=run_task(driver,key+"-"+arm,versions["policies"][arm],case,True,False,False)
                file=root/(key+"-"+arm+".json")
                store_new(file,result["artifact"])
                seals[file.name]=sha(file)
    finally:
        driver.close()
    store_new(OUT/"trajectories-results-seal.json",dict(versions_sha256=lock,files=seals,
              tasks_sha256=sha(OUT/"trajectories-public/tasks.json"),cases_sha256=sha(OUT/"trajectories-public/cases.json")))
    store_new(OUT/"custodian-handoff.json",dict(versions_sha256=lock,seal_sha256=sha(OUT/"trajectories-results-seal.json"),
              results=str(root),deployed=versions["deployed"],source_variants=4,qualification_positions=8,
              qualification="ARM-decisions.json",deliveries="TID-ARM.json"))


if __name__=="__main__":
    {"freeze":freeze,"develop":develop,"audit-dev":lambda:develop(True),
     "evaluate":evaluate,"audit-eval":lambda:evaluate(True)}[sys.argv[1]]()
