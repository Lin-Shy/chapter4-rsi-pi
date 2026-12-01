"""Five full repeats of an accepted pair's original gate, no policy updates."""
import json
import sys
from engineering_study import HOME,read,sha
from execution_feedback_v3 import execute_two_stage
from paired_slot_host import store_new
import replay50 as host

OUT=HOME/"evidence/gate-repeat50-20261122"
PRIOR=HOME/"evidence/consistent50-20261122"
SOURCES=("gate_repeat.py","GATE_REPEAT_PROTOCOL.md","execution_feedback_v3.py","execution_feedback_v2.py",
         "engineering_calc.py","replay50.py","engineering_pi.mjs","water-pi.mjs","package-lock.json")


def freeze():
    decision=read(PRIOR/"events/round1-decision.json")
    assert decision["accepted"]
    cases=read(PRIOR/"plan.json")["rounds"][0]["gates"]
    versions=dict(parent=decision["parent"],candidate=decision["candidate"])
    OUT.mkdir(exist_ok=True)
    for sub in ("calls","source","results","traces"):
        (OUT/sub).mkdir(exist_ok=True)
    for name in SOURCES:
        path=OUT/"source"/name
        if not path.exists():
            path.write_bytes((HOME/name).read_bytes())
        assert sha(path)==sha(HOME/name)
    store_new(OUT/"versions.json",versions)
    store_new(OUT/"cases.json",{f"G{n+1}":c for n,c in enumerate(cases)})
    store_new(OUT/"plan.json",dict(limit=50,primary=40,repetitions=5,physical_sources=2,
              source_decision_sha256=sha(PRIOR/"events/round1-decision.json"),
              versions_sha256=sha(OUT/"versions.json"),cases_sha256=sha(OUT/"cases.json"),
              hashes={f:sha(HOME/f) for f in SOURCES}))


def run(offline=False):
    p=read(OUT/"plan.json")
    assert all(sha(HOME/f)==sha(OUT/"source"/f)==h for f,h in p["hashes"].items())
    assert sha(OUT/"versions.json")==p["versions_sha256"]
    assert sha(OUT/"cases.json")==p["cases_sha256"]
    host.OUT=OUT
    driver=host.Driver(offline)
    versions,cases=read(OUT/"versions.json"),read(OUT/"cases.json")
    files={}
    try:
        for repeat in range(1,6):
            for number,(key,case) in enumerate(cases.items()):
                arms=("parent","candidate") if (repeat+number)%2 else ("candidate","parent")
                for arm in arms:
                    label=f"R{repeat}-{key}-{arm}"
                    trace=execute_two_stage(driver,label,versions[arm],case)
                    request=read(OUT/"calls"/(label+"-draft.request.json"))
                    original=read(PRIOR/"calls"/f"round1-gate{number}-{arm}-draft.request.json")
                    assert request==original
                    store_new(OUT/"traces"/(label+".json"),trace)
                    path=OUT/"results"/(label+".json")
                    store_new(path,trace["final"]["resolved_artifact"])
                    files[path.name]=sha(path)
    finally:
        driver.close()
    store_new(OUT/"results-seal.json",dict(files=files,versions_sha256=p["versions_sha256"],
              cases_sha256=p["cases_sha256"],plan_sha256=sha(OUT/"plan.json")))
    store_new(OUT/"custodian-handoff.json",dict(results=str(OUT/"results"),
              seal_sha256=sha(OUT/"results-seal.json"),repetitions=5,physical_sources=2,
              artifacts=20,format="R{repeat}-G{task}-{parent|candidate}.json",
              scoring="amount, decision, evidence; reconstruct unchanged retention and strict complete gain"))


if __name__=="__main__":
    {"freeze":freeze,"run":run,"audit":lambda:run(True)}[sys.argv[1]]()
