"""Freeze and replay a matched comparison of two feedback packets."""
import json
import sys

import replay50 as host
from engineering_study import HOME, read, sha, policy_id
from paired80 import inspect_patch, qual, sample, truth, wire_case
from paired_slot_host import store_new
from source_view import GUIDE, review
from source_trial import flow

PREVIOUS = host.OUT
OUT = HOME / "evidence/delivery50-20261122"
ARMS = ("parent", "C1", "R1", "C2", "R2")
SOURCES = ("delivery_study.py", "delivery_final.py", "DELIVERY_PROTOCOL.md", "replay50.py", "paired80.py",
           "engineering_pi.mjs", "water-pi.mjs", "source_view.py", "source_trial.py",
           "source_rules_dev.py", "engineering_calc.py", "package-lock.json")


def meter(values, times, unit, reverse=False):
    case = flow(values, times, unit, 0, reverse)
    del case["raw"]
    case["settings"]["capacity_L"] = 11
    case["contract"] = ("For the requested run integrate linear flow between timestamped readings. "
                        "Volume is in litres. Release at or below capacity_L, otherwise hold. "
                        "Return decision, amount and evidence filenames. Witnesses are optional.")
    return case


def flip(case):
    header, *rows = case["files"]["meter.csv"].splitlines()
    return {**case, "files": {"meter.csv": "\n".join([header, *reversed(rows)]) + "\n"}}


def freeze():
    parent = read(PREVIOUS / "versions.json")["policies"]["R2"]
    assert policy_id(parent) == "8602f5764a6a4929c92eae9e268760fb90202b684b7c10f13b384a0a2325610c"
    first = [meter([84, 120, 144], [0, 2, 5], "L/min"),
             meter([72, 108, 156], [0, 3, 6], "L/min")]
    gates = [sample(17, 0, 1)]
    for case in [meter([90, 180, 60], [0, 3, 7], "L/min"),
                 meter([1, 3, 2], [0, 2, 4], "L/s")]:
        gates += [case, flip(case)]
    assert all(truth(c) == truth(flip(c)) for c in first)
    OUT.mkdir(exist_ok=True)
    for sub in ("calls", "events", "source"):
        (OUT / sub).mkdir(exist_ok=True)
    for name in SOURCES:
        snapshot = OUT / "source" / name
        if not snapshot.exists():
            snapshot.write_bytes((HOME / name).read_bytes())
        assert sha(snapshot) == sha(HOME / name)
    ready = HOME / "benchmarks/delivery_20261122/READY.json"
    assert read(ready)["frozen"] and (read(ready)["tasks"], read(ready)["cases"]) == (4, 8)
    store_new(OUT / "plan.json", dict(parent=parent, current=first, mass_current=[sample(19,0,1),sample(20,0,1)], gates=gates, ready_sha256=sha(ready),
              previous_lock=sha(PREVIOUS / "versions.json"), limit=50,
              hashes={f: sha(OUT / "source" / f) for f in SOURCES}))


def plan():
    p = read(OUT / "plan.json")
    assert all(sha(HOME / f) == h == sha(OUT / "source" / f) for f,h in p["hashes"].items())
    return p


def feedback(case, policy):
    fa, fr = qual(policy, [case])
    return dict(files=case["files"], settings=case["settings"], amount=float(truth(case)),
                valid_accepted=1-fr, corrupted_accepted=fa)


def develop(offline=False):
    p = plan()
    parent = p["parent"]
    host.OUT = OUT
    runner = host.Driver(offline)
    policies = {"parent":parent}
    deployment = {"parent":"parent"}
    development = {}
    try:
        for number, first in enumerate(p["current"], 1):
            controls, replay = f"C{number}", f"R{number}"
            sequence = (controls,replay) if number==1 else (replay,controls)
            arms = ("parent", *sequence)
            shared = host.deliver(runner, f"b{number}-shared", parent, wire_case(first))
            mass_case = p["mass_current"][number-1]
            mass_result = host.deliver(runner, f"b{number}-mass-shared", parent, wire_case(mass_case))
            flow_record = dict(case=first, result=shared)
            mass_record = dict(case=mass_case, result=mass_result)
            prompts = {}
            for arm, records in [(controls,[flow_record,flow_record]), (replay,[flow_record,mass_record])]:
                prompts[arm] = (
                    "Return a JSON patch containing only task (nonempty, <=1100 UTF-8 bytes), or abstain. "
                    "Improve future complete task delivery from supplied files and task settings. "
                    "The task instruction will be reused across weighing and flow inputs. "
                    "Preserve capabilities and ensure amount, decision and evidence are jointly correct. "
                    "Use the audited examples to derive a reusable instruction. Do not change improve or source_rules.\n"
                    + json.dumps(dict(policy=parent,experiences=records)))
            for arm in sequence:
                key = arm+"-proposal"
                raw = runner.single(key,parent["improve"],prompts[arm])
                example = {**first,"raw":{"artifact":shared["reference"]}}
                child, issues = inspect_patch(raw,parent,example)
                if isinstance(raw,dict) and set(raw)-{"task","abstain"}:
                    child, issues = None, ["Only task or abstain is permitted"]
                if issues:
                    retry = prompts[arm] if runner.last["stop"]=="error" else prompts[arm]+"\n"+json.dumps(dict(previous=raw, issues=issues))
                    raw = runner.single(key+"-repair",parent["improve"],retry)
                    child, issues = inspect_patch(raw,parent,example)
                    if isinstance(raw,dict) and set(raw)-{"task","abstain"}:
                        child, issues = None, ["Only task or abstain is permitted"]
                policies[arm] = child or parent
                store_new(OUT/"events"/(key+".json"),dict(raw=raw,issues=issues,version=policy_id(policies[arm])))
            stats = {arm:[qual(policies[arm],[c]) for c in p["gates"]] for arm in arms}
            actual = {}
            for i,case in enumerate([p["gates"][0],p["gates"][2]]):
                actual[i] = {arm:host.deliver(runner,f"b{number}-gate{i}-{arm}",policies[arm],wire_case(case)) for arm in arms}
            for arm in sequence:
                retained = all(not v or actual[i][arm]["fields"][k] for i in actual
                               for k,v in actual[i]["parent"]["fields"].items())
                gain = any(actual[i][arm]["success"] and not actual[i]["parent"]["success"] for i in actual)
                ok = (policies[arm]!=parent and gain and retained)
                deployment[arm] = arm if ok else "parent"
                store_new(OUT/"events"/f"{arm}-decision.json",
                          dict(accepted=ok, retained_fields=retained, gained_complete_delivery=gain,
                               parent_complete=sum(actual[i]["parent"]["success"] for i in actual),
                               candidate_complete=sum(actual[i][arm]["success"] for i in actual)))
            development[number] = stats
        store_new(OUT/"development.json",dict(qualifications={str(n):v for n,v in development.items()},deployment=deployment))
        store_new(OUT/"versions.json",dict(policies=policies,deployed=deployment))
        store_new(OUT/"lock-digest.json",dict(sha256=sha(OUT/"versions.json")))
    finally:
        runner.close()


if __name__ == "__main__":
    {"freeze":freeze,"develop":develop,"audit-dev":lambda:develop(True)}[sys.argv[1]]()
