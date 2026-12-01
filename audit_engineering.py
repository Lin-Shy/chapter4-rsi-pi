"""Run offline after sealing. Verify the transmitted evidence, policy ancestry and blind grades."""
import csv
import io
import json
import math
from pathlib import Path

from audit_water import decode,policy_id
from engineering_blind import FINAL,grade
from engineering_calc import materialize
from engineering_followon import EXTRA,grade as supplemental_grade
from engineering_study import BASE,HOME,ROOT,read,sha,valid


def allows(policy,result):
    obj=result["artifact"]
    if not isinstance(obj,dict):
        return False
    numbers={}
    stack=[("",obj)]
    while stack:
        pointer,node=stack.pop()
        if isinstance(node,(list,dict)):
            children=enumerate(node) if isinstance(node,list) else node.items()
            stack.extend((pointer+"/"+str(k).replace("~","~0").replace("/","~1"),v) for k,v in children)
        elif type(node) in (int,float):
            numbers[pointer]=node
    w=result["witnesses"]
    matches={k for k,v in w.items() if k in numbers and isinstance(v,(int,float)) and
             abs(v-numbers[k])<=max(.011,1e-6*abs(numbers[k]))}
    flags={"object":True,"resolved":bool(obj) and not result["errors"],"consistent":set(w)<=matches,
           "covered":set(numbers)<=matches}
    return all(flags[k] for k in policy["checks"])


def qualification(policy):
    cases=[(20,20,True),(7,7,True),(4,None,True),(15,20,False),(17,7,False),(18,18,False),(None,None,False)]
    fa=fr=0
    for n,w,ok in cases:
        result=dict(artifact={"amount":n},errors=[] if n is not None else ["unresolved"],
                    witnesses={} if w is None else {"/amount":w})
        verdict=allows(policy,result)
        fa+=verdict and not ok
        fr+=ok and not verdict
    return [fa,fr]


def audit():
    plan=read(ROOT/"protocol.json")
    assert BASE==plan["base"]
    for name,h in plan["hashes"].items():
        assert sha(ROOT/name)==h
    extra=read(EXTRA/"protocol.json")
    assert sha(HOME/"engineering_followon.py")==extra["source"]
    for name,h in extra["samples"].items():
        assert sha(ROOT/name)==h
    blind=read(FINAL/"plan.json")
    assert sha(HOME/"engineering_blind.py")==blind["source_sha"]
    grade()
    supplemental_grade()
    candidates={policy_id(BASE):BASE}
    deployments=read(ROOT/"events/deployment.json")
    deployments["S"]=read(ROOT/"events/supplement-deployment.json")
    in_flight={}
    sessions=set()
    for file in sorted((ROOT/"calls").glob("*.request.json")):
        label=file.name.removesuffix(".request.json")
        req=read(file)
        res=read(file.with_name(label+".response.json"))
        sent=res["sent"]
        assert sent["model"]==plan["model"] and sent["max_tokens"]==1200 and sent["temperature"]==0
        assert res["calls"]==1 and res["session"] not in sessions
        sessions.add(res["session"])
        assert [x["content"] for x in sent["messages"]]==[req["system"],req["user"]]
        assert res["usage"]["output"]<=1200 and len((req["system"]+req["user"]).encode())<=24000
        prefix,attempt=label.rsplit("-",1)
        previous=in_flight.get(prefix)
        if attempt=="2":
            assert previous and previous[0]==req and previous[1]["stop"]=="error"
        else:
            assert attempt=="1" and previous is None
        in_flight[prefix]=(req,res)
        if label.startswith("dev-"):
            assert all(row["id"] not in req["user"] for row in blind["tasks"])
    assert len(sessions)<=120
    for group in ("dev","final"):
        assert len(list((ROOT/"calls").glob(group+"-*.request.json")))<=60
    for track in ("A","B","S"):
        current=BASE if track!="S" else deployments["A"]
        decisions=sorted((ROOT/"events").glob(track+"-*-decision.json"))
        if track in ("A","B"):
            assert len(decisions)==3
        for file in decisions:
            d=read(file)
            key=file.stem.removesuffix("-decision")
            req,res=in_flight["dev-"+key+"-proposal"]
            assert req["system"]==current["improve"] and d["parent"]==policy_id(current)
            candidate=decode(res["output"]) if res["stop"]!="error" else None
            assert candidate==d["candidate"] and qualification(current)==d["qualification_before"]
            if not valid(candidate) or candidate==current:
                assert not d["accepted"] and not d["paired"]
                continue
            candidates[policy_id(candidate)]=candidate
            before,after=qualification(current),qualification(candidate)
            assert after==d["qualification_after"] and len(d["paired"])==2
            keep=all(a<=b for a,b in zip(after,before))
            gain=before!=after
            for pair in d["paired"]:
                outcomes={}
                for arm in ("parent","child"):
                    short=pair[arm]
                    full=read(ROOT/"events"/(key+"-"+short["sample"]+"-"+arm+".json"))
                    assert short=={k:full[k] for k in short}
                    assert full["policy"]==policy_id(current if arm=="parent" else candidate)
                    outcomes[arm]={**full["fields"],"accepted_correct":full["success"] and full["passed"]}
                for k,p in outcomes["parent"].items():
                    child=outcomes["child"][k]
                    keep=keep and (not p or child)
                    gain=gain or (child and not p)
            assert d["accepted"]==bool(keep and gain)
            if d["accepted"]:
                current=candidate
        assert current==deployments[track]
    for file in sorted((ROOT/"events").glob("*.json")):
        value=read(file)
        if "artifact" not in value:
            continue
        final=file.name.startswith("C4X")
        req,res=in_flight[("final-" if final else "dev-")+file.stem]
        raw=decode(res["output"]) if res["stop"]!="error" else None
        assert raw==value["raw"]
        assert req["system"]==candidates[value["policy"]]["task"]
        files=json.loads(req["user"].split("\n")[-1])
        if final:
            name,arm=file.stem.split("-")
            assert value["policy"]==policy_id(deployments[arm])
            folder=FINAL/"inputs"/name
            task=json.loads(req["user"].split("\n")[0])
            assert task==read(folder/"task.json")
            assert set(files)=={"settings.json","records.json"}
            assert all(files[k]==(folder/k).read_text(encoding="utf8") for k in files)
        else:
            assert files==value["files"]
            text=files["solver.log"]
            meta=dict(line.split("=",1) for line in text.splitlines())
            rows=[list(row.values())[1:] for row in csv.DictReader(io.StringIO(files["samples.csv"])) if row["run"]==meta["run"]]
            times,xs,ys=zip(*[[float(x) for x in r] for r in rows])
            rates=[x*y for x,y in zip(xs,ys)]
            amount=math.fsum(.5*(v+w)*(t-s) for v,w,s,t in zip(rates,rates[1:],times,times[1:]))
            expected="release" if times[-1]==float(meta["requested_end_s"]) and meta["export_status"]=="COMPLETE" else "hold"
            assert math.isclose(amount,value["expected"]["amount"]) and expected==value["expected"]["decision"]
            obj=value["artifact"] if isinstance(value["artifact"],dict) else {}
            fields={"decision":obj.get("decision")==expected,"amount":type(obj.get("amount")) in (float,int) and
                    abs(obj["amount"]-amount)<=.010000001,"evidence":isinstance(obj.get("evidence"),list) and sorted(obj["evidence"])==sorted(files)}
            assert fields==value["fields"] and all(fields.values())==value["success"]
        if not (file.stem.startswith("pilot") and file.stem.endswith("-0")):
            assert list(materialize(raw,files))==[value[k] for k in ("artifact","expressions","witnesses","errors")]
        assert allows(candidates[value["policy"]],value)==value["passed"]
    return {"verified_sessions":len(sessions),"final_inputs":len(blind["tasks"]),
            "original_sealed":len(read(FINAL/"seal.json")),"supplement_sealed":len(read(EXTRA/"seal.json"))}


if __name__=="__main__":
    print(json.dumps(audit()))
