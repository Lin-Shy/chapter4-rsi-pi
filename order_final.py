"""Lock first; consume only material released by custodian. Seal all arms together."""
import json
import sys
from engineering_study import HOME,read,sha,policy_id
from paired_slot_host import store_new
from source_view import review
from order_study import OUT,ARMS,plan as check_plan
import replay50 as host
host.OUT=OUT
Driver,deliver=host.Driver,host.deliver


def evaluate(offline=False):
    check_plan()
    versions=read(OUT/"versions.json")
    lock=read(OUT/"lock-digest.json")["sha256"]
    assert sha(OUT/"versions.json")==lock
    public=OUT/"equivariance-public"
    tasks=read(public/"tasks.json")
    cases=read(public/"cases.json")
    release=read(HOME/"benchmarks/equivariance_20261122/READY.json")
    handoff=read(OUT/"handoff.json")
    assert handoff["lock_sha256"]==lock and handoff["commitment_sha256"]==release["commitment_sha256"]
    assert release["frozen"] and check_plan()["ready_sha256"]==sha(HOME/"benchmarks/equivariance_20261122/READY.json")
    assert len(tasks)==handoff["tasks"]==release["tasks"]==4 and len(cases)==handoff["cases"]==8
    manifest=dict(lock=lock,tasks_sha256=sha(public/"tasks.json"),cases_sha256=sha(public/"cases.json"),
                  arms={a:policy_id(versions["policies"][a]) for a in ARMS},input_ids=sorted(tasks))
    store_new(OUT/"equivariance-eval-plan.json",manifest)
    root=OUT/"equivariance-results"
    root.mkdir(exist_ok=True)
    pi=Driver(offline)
    seals={}
    try:
        for arm in ARMS:
            p=versions["policies"][arm]
            answers={k:review(c,p)["passed"] for k,c in cases.items()}
            path=root/(arm+"-decisions.json")
            store_new(path,answers)
            seals[path.name]=sha(path)
        for i,(k,c) in enumerate(sorted(tasks.items())):
            j=i%len(ARMS)
            order=ARMS[j:]+ARMS[:j]
            for arm in order:
                p=versions["policies"][arm]
                # The model sees only this task's public settings, instructions and source files.
                wire={**c,"contract":c["contract"]+"\nTask settings: "+json.dumps(c["settings"])}
                row=deliver(pi,k+"-"+arm,p,wire,None,development=False)
                path=root/(k+"-"+arm+".json")
                store_new(path,row["artifact"])
                seals[path.name]=sha(path)
    finally: pi.close()
    store_new(OUT/"equivariance-results-seal.json",dict(versions_sha256=lock,files=seals,
              tasks_sha256=manifest["tasks_sha256"],cases_sha256=manifest["cases_sha256"]))
    store_new(OUT/"custodian-handoff.json",dict(versions_sha256=lock,
              seal_sha256=sha(OUT/"equivariance-results-seal.json"),results=str(root),
              qualification="ARM-decisions.json maps R IDs to Booleans",deliveries="TID-ARM.json is final materialized artifact",
              deployed=versions["deployed"],source_variants=len(tasks),qualification_positions=len(cases)))


if __name__=="__main__":
    evaluate(sys.argv[1:]==["audit"])
