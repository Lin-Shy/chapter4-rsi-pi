"""Pre-lock development experiment. No reference or blind-package import in verifier."""
import json
import subprocess
import sys
from decimal import Decimal
from itertools import combinations
from pathlib import Path

from audit_water import decode,policy_id
from engineering_calc import materialize,verdict
from engineering_study import HOME,read,sha,write
from pack_dev_stage import once
from source_view import GUIDE,review,validate

ROOT=HOME/"evidence/source-interface-20261122"
PRIOR=["engineering-20261121","pack-dev-stage2","qual-round-20261121"]
MASSTEXT="Net volume in L = (loaded mass minus tare in grams) / (1000 times density in kg/L). Release at or below capacity. Optional witnesses may be absent."
FLOWTEXT="Select requested run, sort samples by time and integrate flow by trapezoids over available readings to get litres (60 seconds per minute). Release only with both endpoints and no gap exceeding max_gap_s. Optional witnesses may be absent."


def mass(tare,loaded,rho,reported,reverse=False):
    data=[("tare",tare),("loaded",loaded)]
    if reverse: data.reverse()
    return dict(contract=MASSTEXT,files={"balance.csv":"item,grams\n"+"".join(f"{k},{v}\n" for k,v in data)},
                settings={"density_kg_L":rho,"capacity_L":5},
                raw={"artifact":{"amount":reported,"unit":"L","decision":"release"}})


def flow(values,times,unit,reported,reverse=False):
    data=[("water",t,v,unit) for t,v in zip(times,values)]
    if reverse: data.reverse()
    data.insert(1,("prior",0,50,unit))
    return dict(contract=FLOWTEXT,settings={"run":"water","window_s":[min(times),max(times)],
                "max_gap_s":max(times),"requested_unit":"L"},
                files={"meter.csv":"run,time_s,flow,unit\n"+"".join(",".join(map(str,r))+"\n" for r in data)},
                raw={"artifact":{"amount":reported,"unit":"L","decision":"release"}})


def truth(case):
    """Independent decimal calculation on the printed records; only called on local development fixtures."""
    import csv,io
    settings=case["settings"]
    if "balance.csv" in case["files"]:
        rows={r["item"]:Decimal(r["grams"]) for r in csv.DictReader(io.StringIO(case["files"]["balance.csv"]))}
        return (rows["loaded"]-rows["tare"])/(1000*Decimal(str(settings["density_kg_L"])))
    rows=sorted((Decimal(r["time_s"]),Decimal(r["flow"])/(60 if r["unit"]=="L/min" else 1))
                for r in csv.DictReader(io.StringIO(case["files"]["meter.csv"])) if r["run"]==settings["run"])
    return sum((u+v)*(b-a)/2 for (a,u),(b,v) in zip(rows,rows[1:]))


def freeze():
    counts=[len(list((HOME/"evidence"/k/"calls").glob("*.request.json"))) for k in PRIOR]
    assert counts==[91,19,8]
    p=read(HOME/"evidence/qual-round-20261121/locked.json")["deployed"]
    dev=[[mass(200,1200,1,1),mass(200,1450,1,1)],
         [flow([60,60],[0,3],"L/min",3),flow([60,100],[0,3],"L/min",3)]]
    gates=[[mass(180,980,1,.8,True),mass(180,1180,1,.8,True)],
           [mass(350,1460,.99,1),mass(350,1340,.99,1)],
           [flow([2,3,4],[0,2,4],"L/s",12,True),flow([2,3,8],[0,2,4],"L/s",12,True)],
           [flow([30,90],[0,5],"L/min",3),flow([30,42],[0,5],"L/min",3)]]
    ROOT.mkdir()
    (ROOT/"calls").mkdir()
    files=["source_trial.py","source_view.py","engineering_calc.py","engineering_pi.mjs","water-pi.mjs","SOURCE_PROTOCOL.md"]
    (ROOT/"source").mkdir()
    for f in files: (ROOT/"source"/f).write_bytes((HOME/f).read_bytes())
    write(ROOT/"plan.json",dict(counts=counts,limit=2,parent=dict(**p,source_rules=[]),old_parent=p,
         dev=dev,gates=gates,hashes={f:sha(HOME/f) for f in files}))


def replay(pairs,policy):
    results=[]
    for pair in pairs:
        rows=[]
        for case in pair:
            actual=truth(case)
            label=Decimal(str(case["raw"]["artifact"]["amount"]))==actual
            rows.append(dict(expected_amount=str(actual),correct=label,**review(case,policy)))
        assert {r["correct"] for r in rows}=={True,False}
        results.append(rows)
    return dict(rows=results,separated=sum(all(r["correct"]==r["passed"] for r in row) for row in results),
                fa=sum(not r["correct"] and r["passed"] for row in results for r in row),
                fr=sum(r["correct"] and not r["passed"] for row in results for r in row))


def old_proof(pairs):
    checks=["object","resolved","consistent","covered"]
    evidence=[]
    for pair in pairs:
        inputs=[]
        for case in pair:
            a,_,w,e=materialize(case["raw"],case["files"])
            inputs.append([a,w,e])
        assert inputs[0]==inputs[1] and pair[0]["raw"]==pair[1]["raw"] and pair[0]["settings"]==pair[1]["settings"]
        assert all(verdict(*inputs[0],s)==verdict(*inputs[1],s) for n in range(1,5) for s in combinations(checks,n))
        evidence.append(dict(verdict_args=inputs[0],expected=[str(truth(c)) for c in pair],indistinguishable_configs=15))
    return evidence


def run(offline=False):
    plan=read(ROOT/"plan.json")
    for f,h in plan["hashes"].items(): assert sha(HOME/f)==sha(ROOT/"source"/f)==h
    assert [len(list((HOME/"evidence"/k/"calls").glob("*.request.json"))) for k in PRIOR]==plan["counts"]
    parent=plan["parent"]
    once(ROOT/"input_audit.json",old_proof(plan["dev"]+plan["gates"]))
    baseline=replay(plan["gates"],parent)
    prompt=("Propose your own read-only numerical acceptance policy for future clean-water handoffs. "
            "The previous validator sees only resolved reports, optional witness values and errors. Same report can be right or wrong "
            "with different original readings. Preserve valid reports without witnesses while rejecting incorrect quantities. "
            "Your instructions on this turn describe a persistent policy, not a single task answer. "+GUIDE+
            " Additional functions: sortnum(list_of_rows,'key') returns rows sorted numerically on key; trapz(y,x) integrates sample vectors. "
            "Choose your rules from the development evidence; unrelated file schemas can fall back to the parent. No benchmark IDs. "
            "Source files and task settings are equally readable by both versions.\n"+
            json.dumps([{"inputs":pair,"correct_amounts":[str(truth(c)) for c in pair]} for pair in plan["dev"]]))
    candidate=None
    records=[]
    for i in (1,2):
        request=ROOT/"calls"/f"{i}.request.json"
        response=ROOT/"calls"/f"{i}.response.json"
        payload=dict(system=parent["improve"],user=prompt)
        if not request.exists():
            assert not offline and len(list((ROOT/"calls").glob("*.request.json")))<2
            write(request,payload)
            proc=subprocess.run(["node","engineering_pi.mjs"],input=json.dumps(payload)+"\n",capture_output=True,
                text=True,encoding="utf8",cwd=HOME,check=True)
            write(response,json.loads(proc.stdout))
        assert read(request)==payload
        result=read(response) if response.exists() else {"stop":"error","output":""}
        proposal=decode(result["output"]) if result.get("httpStatus")==200 and result["stop"]!="error" else None
        info={"attempt":i,"proposal":proposal}
        candidate=None
        try:
            validate(proposal)
            candidate=dict(**plan["old_parent"],**proposal)
            feedback=replay(plan["dev"],candidate)
            info["development"]=feedback
            if feedback["separated"]==2 and feedback["fr"]==0:
                records.append(info)
                break
        except (ValueError,TypeError,KeyError,SyntaxError) as exc:
            info["error"]=str(exc)[:240]
        records.append(info)
        if i==1 and result["stop"]!="error":
            prompt+="\nYour previous policy and development-only replay follow. Revise if warranted.\n"+json.dumps(info)
    child=replay(plan["gates"],candidate) if candidate else None
    accepted=bool(child and child["separated"]>=2 and child["fr"]==0 and child["fa"]<baseline["fa"] and
                  all(not r["error"] for pair in child["rows"] for r in pair))
    deployed=candidate if accepted else parent
    once(ROOT/"locked.json",dict(parent=parent,candidate=candidate,proposals=records,baseline=baseline,child=child,
         accepted=accepted,deployed=deployed,version=policy_id(deployed)))


if __name__=="__main__":
    {"freeze":freeze,"run":run,"audit":lambda:run(True)}[sys.argv[1]]()
