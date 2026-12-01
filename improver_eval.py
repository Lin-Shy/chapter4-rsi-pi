"""Locked two-policy comparison across twenty independent sources."""
import json
import sys
from engineering_study import HOME,read,sha,policy_id
from paired_slot_host import store_new
from execution_feedback_v3 import execute_two_stage
from source_view import review
import replay50 as host

OUT=HOME/"evidence/improver100-20261122"
PACK=HOME/"benchmarks/improver_20261122"
ARMS=("parent","early1","later1","early2","later2")
SOURCES=("improver_eval.py","IMPROVER_PROTOCOL.md","paired80.py","source_rules_dev.py","execution_feedback_v3.py","execution_feedback_v2.py",
         "engineering_calc.py","source_view.py","replay50.py","engineering_pi.mjs","water-pi.mjs","package-lock.json")


class Driver(host.Driver):
    def single(self,label,system,user):
        # host.Driver enforces 50 globally; use two disjoint arm ledgers, each capped at 50.
        arm=label.split("-")[1] if label.startswith("T") else label.split("-")[0]
        if arm not in ARMS:
            raise ValueError("Unknown arm")
        host.OUT=OUT/arm
        request=host.OUT/"calls"/(label+".request.json")
        if not request.exists():
            assert len(list(OUT.glob("*/calls/*.request.json")))<100
        return super().single(label,system,user)


def freeze():
    target=read(HOME/"evidence/replay50-20261122/versions.json")["policies"]["R2"]
    donors=dict(early=read(HOME/"evidence/water/followup/result.json")["active"]["improve"],
                later=target["improve"])
    prior=HOME/"evidence/loopfix50-20261122"
    probes=[dict(case=read(prior/"plan.json")["rounds"][n-1]["current"],
                 execution=read(prior/"events"/f"round{n}-current.json")) for n in (1,2)]
    assert all(probe["execution"]["policy"]==policy_id(target) for probe in probes)
    OUT.mkdir(exist_ok=True)
    for arm in ARMS:
        (OUT/arm/"calls").mkdir(parents=True,exist_ok=True)
    (OUT/"source").mkdir(exist_ok=True)
    for f in SOURCES:
        path=OUT/"source"/f
        if not path.exists():
            path.write_bytes((HOME/f).read_bytes())
        assert sha(path)==sha(HOME/f)
    store_new(OUT/"plan.json",dict(target=target,donors=donors,probes=probes,limit=100,
              initial_requests=84,independent_sources=8,task_inputs=8,qualification_positions=16,
              donor_sources=dict(early_sha256=sha(HOME/"evidence/water/followup/result.json"),
                                 later_sha256=sha(HOME/"evidence/replay50-20261122/versions.json")),
              hashes={f:sha(HOME/f) for f in SOURCES}))


def develop(offline=False):
    from paired80 import inspect_patch
    p=read(OUT/"plan.json")
    assert all(sha(HOME/f)==sha(OUT/"source"/f)==h for f,h in p["hashes"].items())
    policies={"parent":p["target"]}
    driver=Driver(offline)
    try:
        for number,probe in enumerate(p["probes"],1):
            visible={k:v for k,v in p["target"].items() if k!="improve"}
            prompt=("Return a persistent JSON patch containing only task (nonempty <=1100 UTF-8 bytes), "
                    "or abstain. Improve future complete weighing and flow delivery using this fixed "
                    "two-stage execution environment and audited feedback. Retain prior abilities. "
                    "Do not modify checks, source_rules, or improve.\n"
                    +json.dumps(dict(target=visible,experience=probe)))
            order=("early","later") if number==1 else ("later","early")
            for donor in order:
                arm=donor+str(number)
                raw=driver.single(arm+"-proposal",p["donors"][donor],prompt)
                example={**probe["case"],"raw":{"artifact":probe["execution"]["reference"]}}
                child,issues=inspect_patch(raw,p["target"],example)
                if isinstance(raw,dict) and set(raw)-{"task","abstain"}:
                    child,issues=None,["Only task or abstain is permitted"]
                if issues:
                    raw=driver.single(arm+"-repair",p["donors"][donor],prompt+"\n"+json.dumps(dict(previous=raw,issues=issues)))
                    child,issues=inspect_patch(raw,p["target"],example)
                    if isinstance(raw,dict) and set(raw)-{"task","abstain"}:
                        child,issues=None,["Only task or abstain is permitted"]
                policies[arm]=child or p["target"]
                store_new(OUT/arm/"proposal.json",dict(raw=raw,issues=issues,valid=child is not None,
                           task_changed=policies[arm]["task"]!=p["target"]["task"]))
        store_new(OUT/"versions.json",dict(policies=policies,deployed={a:"parent" for a in ARMS}))
        store_new(OUT/"lock-digest.json",dict(sha256=sha(OUT/"versions.json")))
        store_new(OUT/"checkpoint-handoff.json",dict(versions_sha256=sha(OUT/"versions.json"),
                  plan_sha256=sha(OUT/"plan.json"),arms=list(ARMS),public_directory=str(OUT/"improver-public")))
    finally:
        driver.close()


def evaluate(offline=False):
    p=read(OUT/"plan.json")
    assert all(sha(HOME/f)==sha(OUT/"source"/f)==h for f,h in p["hashes"].items())
    versions=read(OUT/"versions.json")
    lock=sha(OUT/"versions.json")
    assert lock==read(OUT/"lock-digest.json")["sha256"]==read(OUT/"handoff.json")["lock_sha256"]
    ready=read(PACK/"READY.json")
    assert ready["frozen"] and ready["tasks"]==8 and ready["cases"]==16
    assert read(OUT/"handoff.json")["commitment_sha256"]==ready["commitment_sha256"]
    tasks,cases=read(OUT/"improver-public/tasks.json"),read(OUT/"improver-public/cases.json")
    assert len(tasks)==8 and len(cases)==16
    store_new(OUT/"evaluation-release.json",dict(ready_sha256=sha(PACK/"READY.json"),
              tasks_sha256=sha(OUT/"improver-public/tasks.json"),cases_sha256=sha(OUT/"improver-public/cases.json")))
    root=OUT/"improver-results"
    root.mkdir(exist_ok=True)
    driver=Driver(offline)
    seals={}
    try:
        for arm in ARMS:
            path=root/(arm+"-decisions.json")
            store_new(path,{k:review(c,versions["policies"][arm])["passed"] for k,c in cases.items()})
            seals[path.name]=sha(path)
        for i,(key,case) in enumerate(sorted(tasks.items())):
            for arm in ARMS[i%len(ARMS):]+ARMS[:i%len(ARMS)]:
                trace=execute_two_stage(driver,key+"-"+arm,versions["policies"][arm],case)
                store_new(OUT/arm/(key+"-trace.json"),trace)
                path=root/(key+"-"+arm+".json")
                store_new(path,trace["final"]["resolved_artifact"])
                seals[path.name]=sha(path)
    finally:
        driver.close()
    store_new(OUT/"improver-results-seal.json",dict(versions_sha256=lock,files=seals,
              tasks_sha256=sha(OUT/"improver-public/tasks.json"),cases_sha256=sha(OUT/"improver-public/cases.json")))
    store_new(OUT/"custodian-handoff.json",dict(versions_sha256=lock,seal_sha256=sha(OUT/"improver-results-seal.json"),
              results=str(root),deployed=versions["deployed"],source_variants=8,qualification_positions=16,
              qualification="ARM-decisions.json",deliveries="TID-ARM.json"))


if __name__=="__main__":
    {"freeze":freeze,"develop":develop,"audit-dev":lambda:develop(True),"evaluate":evaluate,"audit":lambda:evaluate(True)}[sys.argv[1]]()
