"""Locked two-policy comparison across twenty independent sources."""
import json
import sys
from engineering_study import HOME,read,sha,policy_id
from paired_slot_host import store_new
from execution_feedback_v3 import execute_two_stage
from source_view import review
import replay50 as host

OUT=HOME/"evidence/repeat100-20261122"
PACK=HOME/"benchmarks/expanded_20261122"
ARMS=("fixed","evolved")
SOURCES=("repeat_eval.py","REPEAT_PROTOCOL.md","execution_feedback_v3.py","execution_feedback_v2.py",
         "engineering_calc.py","source_view.py","replay50.py","engineering_pi.mjs","water-pi.mjs","package-lock.json")


class Driver(host.Driver):
    def single(self,label,system,user):
        # host.Driver enforces 50 globally; use two disjoint arm ledgers, each capped at 50.
        if label.split("-")[1] not in ARMS:
            raise ValueError("Unknown arm label")
        host.OUT=OUT/label.split("-")[1]
        return super().single(label,system,user)


def freeze():
    prior=HOME/"evidence/consistent50-20261122/versions.json"
    all_policies=read(prior)["policies"]
    OUT.mkdir(exist_ok=True)
    for arm in ARMS:
        (OUT/arm/"calls").mkdir(parents=True,exist_ok=True)
    (OUT/"source").mkdir(exist_ok=True)
    for f in SOURCES:
        path=OUT/"source"/f
        if not path.exists():
            path.write_bytes((HOME/f).read_bytes())
        assert sha(path)==sha(HOME/f)
    policies={a:all_policies[a] for a in ARMS}
    assert {k:v for k,v in policies["fixed"].items() if k!="task"}=={k:v for k,v in policies["evolved"].items() if k!="task"}
    reference=HOME/"evidence/expanded100-20261122"
    store_new(OUT/"plan.json",dict(reference_versions_sha256=sha(reference/"versions.json"),
              reference_tasks_sha256=sha(reference/"expanded-public/tasks.json"),
              reference_cases_sha256=sha(reference/"expanded-public/cases.json"),
              prior_sha256=sha(prior),limit=100,initial_requests=80,
              independent_sources=20,task_inputs=20,qualification_positions=40,
              hashes={f:sha(HOME/f) for f in SOURCES}))
    store_new(OUT/"versions.json",dict(policies=policies,deployed={a:a for a in ARMS}))
    store_new(OUT/"lock-digest.json",dict(sha256=sha(OUT/"versions.json")))
    store_new(OUT/"checkpoint-handoff.json",dict(versions_sha256=sha(OUT/"versions.json"),
              plan_sha256=sha(OUT/"plan.json"),arms=list(ARMS),public_directory=str(OUT/"repeat-public")))


def evaluate(offline=False):
    p=read(OUT/"plan.json")
    assert all(sha(HOME/f)==sha(OUT/"source"/f)==h for f,h in p["hashes"].items())
    versions=read(OUT/"versions.json")
    lock=sha(OUT/"versions.json")
    assert lock==read(OUT/"lock-digest.json")["sha256"]==read(OUT/"handoff.json")["lock_sha256"]
    ready=read(PACK/"READY.json")
    assert ready["frozen"] and ready["tasks"]==20 and ready["cases"]==40
    assert read(OUT/"handoff.json")["commitment_sha256"]==ready["commitment_sha256"]
    tasks,cases=read(OUT/"repeat-public/tasks.json"),read(OUT/"repeat-public/cases.json")
    assert len(tasks)==20 and len(cases)==40
    assert sha(OUT/"repeat-public/tasks.json")==p["reference_tasks_sha256"]
    assert sha(OUT/"repeat-public/cases.json")==p["reference_cases_sha256"]
    assert sha(OUT/"versions.json")==p["reference_versions_sha256"]
    store_new(OUT/"evaluation-release.json",dict(ready_sha256=sha(PACK/"READY.json"),
              tasks_sha256=sha(OUT/"repeat-public/tasks.json"),cases_sha256=sha(OUT/"repeat-public/cases.json")))
    root=OUT/"repeat-results"
    root.mkdir(exist_ok=True)
    driver=Driver(offline)
    seals={}
    try:
        for arm in ARMS:
            path=root/(arm+"-decisions.json")
            store_new(path,{k:review(c,versions["policies"][arm])["passed"] for k,c in cases.items()})
            seals[path.name]=sha(path)
        for i,(key,case) in enumerate(sorted(tasks.items())):
            for arm in ARMS[i%2:]+ARMS[:i%2]:
                trace=execute_two_stage(driver,key+"-"+arm,versions["policies"][arm],case)
                store_new(OUT/arm/(key+"-trace.json"),trace)
                path=root/(key+"-"+arm+".json")
                store_new(path,trace["final"]["resolved_artifact"])
                seals[path.name]=sha(path)
    finally:
        driver.close()
    store_new(OUT/"repeat-results-seal.json",dict(versions_sha256=lock,files=seals,
              tasks_sha256=sha(OUT/"repeat-public/tasks.json"),cases_sha256=sha(OUT/"repeat-public/cases.json")))
    store_new(OUT/"custodian-handoff.json",dict(versions_sha256=lock,seal_sha256=sha(OUT/"repeat-results-seal.json"),
              results=str(root),deployed=versions["deployed"],source_variants=20,qualification_positions=40,
              qualification="ARM-decisions.json",deliveries="TID-ARM.json"))


if __name__=="__main__":
    {"freeze":freeze,"evaluate":evaluate,"audit":lambda:evaluate(True)}[sys.argv[1]]()
