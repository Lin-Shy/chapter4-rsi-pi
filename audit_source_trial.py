"""Audit the frozen experiment. Post-hoc capability control uses local fixtures only."""
import copy
import itertools
import json
from pathlib import Path
from engineering_study import HOME,read,sha,policy_id
from pack_dev_stage import once
from source_trial import ROOT,replay,run
from source_trial_blind import OUT,run as blind
from source_view import expr,review


def control():
    # Constructed by the researcher after scoring. Never applied to the independent package.
    p=copy.deepcopy(read(ROOT/"plan.json")["parent"])
    p["source_rules"]=[
        {"when":"'balance.csv' in files","let":{
         "t":"sum([float(r['grams']) for r in files['balance.csv'] if r['item']=='tare'])",
         "g":"sum([float(r['grams']) for r in files['balance.csv'] if r['item']=='loaded'])",
         "v":"(g-t)/(1000*settings['density_kg_L'])"},
         "accept":"abs(a['amount']-v)<1e-8"},
        {"when":"'meter.csv' in files","let":{
         "rows":"sortnum([r for r in files['meter.csv'] if r['run']==settings['run']], 'time_s')",
         "v":"trapz([float(r['flow'])/(60 if r['unit']=='L/min' else 1) for r in rows],[float(r['time_s']) for r in rows])"},
         "accept":"abs(a['amount']-v)<1e-8"}]
    return p


def audit():
    run(offline=True)
    scores=blind()
    plan,lock=read(ROOT/"plan.json"),read(ROOT/"locked.json")
    positive=control()
    proof=replay(plan["gates"],positive)
    assert proof["separated"]==4 and proof["fa"]==proof["fr"]==0
    earlier=read(HOME/"evidence/qual-round-20261121/locked.json")
    assert earlier["deployed"]==plan["old_parent"]
    assert {k:v for k,v in lock["parent"].items() if k!="source_rules"}==earlier["deployed"]
    assert lock["parent"]["source_rules"]==[]
    witness_sessions=set()
    totals={"input":0,"output":0,"cacheRead":0,"cacheWrite":0,"ms":0}
    for f in (ROOT/"calls").glob("*.request.json"):
        req=read(f)
        res=read(f.with_name(f.name.replace("request","response")))
        assert req["system"]==earlier["deployed"]["improve"] and res["sent"]["model"]=="deepseek-v4.1-flash"
        assert res["calls"]==1 and res["session"] not in witness_sessions
        witness_sessions.add(res["session"])
        assert [x["content"] for x in res["sent"]["messages"]]==[req["system"],req["user"]]
        assert res["usage"]["output"]<=1200
        for k in res["usage"]: totals[k]+=res["usage"][k]
        totals["ms"]+=res["ms"]
    assert sum(plan["counts"])+len(witness_sessions)<=120
    raw=lock["proposals"][-1]["proposal"]["source_rules"][0]["let"]["bal"]
    try:
        expr(raw,{"files":{}})
    except ValueError as exc:
        diagnostic={"binding":"bal","expression":raw,"exception":str(exc)}
    else:
        raise AssertionError("reported failure did not reproduce")
    fixture=plan["gates"][0]
    for a,b in itertools.permutations(fixture):
        changed=copy.deepcopy(a)
        changed["files"]=b["files"]
        assert review(changed,positive)["passed"]==review(b,positive)["passed"]
    result=dict(old_parent=policy_id(earlier["deployed"]),extended_parent=policy_id(plan["parent"]),
        decisions=scores,source_positive_control=proof,control_policy=positive,first_runtime_error=diagnostic,
        calls=len(witness_sessions),cumulative=sum(plan["counts"])+len(witness_sessions),cost=totals)
    once(ROOT/"offline-audit.json",result)
    print(json.dumps({k:result[k] for k in ("old_parent","extended_parent","calls","cumulative","cost","first_runtime_error")}))


if __name__=="__main__":
    audit()
