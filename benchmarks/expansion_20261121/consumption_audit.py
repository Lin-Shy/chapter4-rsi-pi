"""Read-only evidence reconciliation. Emit a snapshot on stdout, no model calls."""
import hashlib
import csv
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

PACK=Path(__file__).resolve().parent
RUN=PACK.parents[1]/"evidence/engineering-20261121"
ROOT=PACK.parents[2]
BLIND=RUN/"blind"
DEV=RUN.parent/"pack-dev-stage2"

def read(p):
    return json.loads(p.read_bytes())

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def relative(p):
    return p.relative_to(ROOT).as_posix()

def audit_arm(label,item,inputs,folder,receipt,grade):
    output=BLIND/"outputs"/(label+".json")
    event=RUN/"events"/(label+".json")
    attempts=[]
    decoded=None
    for req in sorted((RUN/"calls").glob("final-"+label+"-*.request.json")):
        res=req.with_name(req.name.replace(".request.",".response."))
        message=read(req)["user"]
        contract,_,tail=message.partition("\n")
        assert json.loads(contract)==json.loads(inputs["task.json"])
        assert json.loads(tail.rsplit("\n",1)[1])=={f:v.decode() for f,v in inputs.items() if f!="task.json"}
        r=read(res)
        assert any(m["role"]=="user" and m["content"]==message for m in r["sent"]["messages"])
        if r["httpStatus"]==200 and r.get("stop")!="error":
            try:
                decoded=json.loads(re.sub(r"^```(?:json)?\s*|\s*```$","",r["output"].strip(),flags=re.I))
            except ValueError:
                decoded=None
        attempts.append(dict(request=relative(req),response=relative(res),session=r["session"],http_status=r["httpStatus"],
                             response_sha256=sha(res),request_sha256=sha(req)))
    assert attempts and any(a["http_status"]==200 for a in attempts)
    assert read(event)["raw"]==decoded and sha(output)==receipt[label] and read(event)["artifact"]==read(output)
    assert grade[label]["id"]==item["id"]
    replay=subprocess.run([sys.executable,"-B",str(PACK/"pack.py"),"grade",item["id"],str(output)],capture_output=True)
    assert json.loads(replay.stdout)==grade[label] and replay.returncode==int(not grade[label]["pass"])
    return dict(arm=label.split("-")[1],cohort=folder.name,dispatched=True,ran=True,sealed=True,blind_graded=True,
                calls=attempts,event=relative(event),output=relative(output),output_sha256=receipt[label],
                seal=relative(folder/"seal.json"),grade=relative(folder/"grades.json"),grade_key=label,passed=grade[label]["pass"],replay_agrees=True)

def development(tasks,ready):
    plan=read(DEV/"protocol.json")
    assert plan["judge"]==ready["judge_sha256"]
    for name,digest in plan["hashes"].items():
        assert sha(DEV/name)==digest
    selected={t["id"]:t for t in plan["tasks"]}
    assert set(selected)=={t["id"] for t in ready["tasks"] if t["split"]=="development"}
    table=list(csv.DictReader((DEV/"attempts.csv").read_text(encoding="utf-8-sig").splitlines()))
    calls={}
    for row in table:
        label=row["label"]
        req=DEV/"calls"/(label+".request.json")
        res=DEV/"calls"/(label+".response.json")
        q,r=read(req),read(res)
        assert [m["content"] for m in r["sent"]["messages"]]==[q["system"],q["user"]]
        assert r["session"]==row["session"] and r["stop"]==row["status"]
        calls[label]=dict(request=relative(req),response=relative(res),request_sha256=sha(req),response_sha256=sha(res),
                          session=r["session"],received=r["httpStatus"]==200 and r["stop"]!="error")
    assert len({a["session"] for a in calls.values()})==len(table)==len(calls)==len(list((DEV/"calls").glob("*.request.json")))
    proposals={k:v for k,v in calls.items() if "proposal" in k}
    used=set(proposals)
    missing=read(DEV/"missing-protocol.json")
    assert sha(DEV/"calls/base-C4X01.request.json")==missing["payload_sha"]==sha(DEV/"calls/missing-C4X01.request.json")==sha(DEV/"calls/base-C4X01-retry.request.json")
    events={}
    for row in tasks:
        tid=row["id"]
        if tid not in selected:
            continue
        item=selected[tid]
        assert row["package_sha256"]==item["sha256"]
        work=DEV/"inputs"/tid
        with ZipFile(PACK/item["archive"]) as z:
            data={name:z.read(name) for name in z.namelist()}
        assert all((work/k).read_bytes()==v for k,v in data.items())
        row.update(selected=True,dispatch_dir=relative(work))
        for path in sorted((DEV/"events").glob("*-"+tid+".json")):
            label=path.stem
            e=read(path)
            output=DEV/"submissions"/path.name
            assert read(output)==e["artifact"] and e["sample"]==tid
            replay=subprocess.run([sys.executable,"-B",str(PACK/"pack.py"),"grade",tid,str(output)],capture_output=True)
            assert json.loads(replay.stdout)==e["official"] and replay.returncode==int(not e["success"])
            keys=[k for k in (label,label+"-retry") if k in calls]
            assert keys and not used.intersection(keys)
            used.update(keys)
            decoded=None
            for k in keys:
                q=read(ROOT/calls[k]["request"])["user"]
                task,_=json.JSONDecoder().raw_decode(q)
                assert task==json.loads(data["task.json"]) and json.loads(q.splitlines()[-1])=={f:v.decode() for f,v in data.items() if f!="task.json"}
                if calls[k]["received"]:
                    raw=read(ROOT/calls[k]["response"])["output"].strip()
                    decoded=json.loads(re.sub(r"^```(?:json)?\s*|\s*```$","",raw,flags=re.I))
            assert decoded==e["raw"]
            events[label]=e
            cohort="development_baseline" if label.startswith("base-") else "independent_retest" if label.startswith("missing-") else "development_candidate"
            row["arms"].append(dict(arm=label,cohort=cohort,dispatched=True,ran=True,calls=[calls[k] for k in keys],
                                    received=any(calls[k]["received"] for k in keys),report_present=e["artifact"] is not None,
                                    event=relative(path),event_sha256=sha(path),output=relative(output),output_sha256=sha(output),
                                    grade=relative(path),grade_key="official",passed=e["success"],blind_graded=False,replay_agrees=True))
    assert used==set(calls)
    for i in (1,2,3):
        decision=read(DEV/"events"/f"round{i}-decision.json")
        for pair in decision["paired"]:
            tid=pair["parent"]["sample"]
            for arm,label in [("parent","base-"+tid),("child",f"round{i}-child-"+tid)]:
                assert all(events[label][k]==v for k,v in pair[arm].items())
    return dict(protocol=relative(DEV/"protocol.json"),retest_protocol=relative(DEV/"missing-protocol.json"),proposals=proposals,
                task_requests=len(calls)-len(proposals),proposal_requests=len(proposals),responses=sum(c["received"] for c in calls.values()),
                submission_records=len(events),reports=sum(e["artifact"] is not None for e in events.values()))

def main():
    ready=read(PACK/"READY.json")
    plan=read(BLIND/"plan.json")
    assert plan["version"]==ready["version"] and plan["judge"]==ready["judge_sha256"]
    assert all(sha(PACK/f)==h for f,h in plan["judge"].items())
    selected={t["id"]:t for t in plan["tasks"]}
    tasks=[]
    for t in ready["tasks"]:
        tid=t["id"]
        archive=PACK/t["archive"]
        assert sha(archive)==t["sha256"]
        row=dict(id=tid,package_sha256=t["sha256"],split=t["split"],selected=tid in selected,arms=[])
        tasks.append(row)
        if tid not in selected:
            continue
        assert selected[tid]["sha256"]==t["sha256"]
        with ZipFile(archive) as z:
            inputs={name:z.read(name) for name in z.namelist()}
        path=BLIND/"inputs"/tid
        for name,data in inputs.items():
            assert (path/name).read_bytes()==data and selected[tid]["public_files"][name]==sha(path/name)
        row["dispatch_dir"]=relative(path)
        for arm in ("base","A","B","S"):
            folder=RUN/("supplement" if arm=="S" else "blind")
            row["arms"].append(audit_arm(tid+"-"+arm,t,inputs,folder,read(folder/"seal.json"),read(folder/"grades.json")))
    dev=development(tasks,ready)
    qualification=PACK.parent/"qualification_20261121/research/consumption_audit.json"
    qualification_scope=None
    if qualification.exists():
        q=read(qualification)
        qualification_scope=dict(audit=relative(qualification),sha256=sha(qualification),instances=q["instances"],
                                 distinct_sources=q["distinct_sources"],arms=list(q["arms"]),
                                 unit="candidate handoffs assessed offline; separate from task delivery denominators")
    summary={}
    for task in tasks:
        for a in task["arms"]:
            total=summary.setdefault(a["cohort"],dict(scored=0,passed=0))
            total["scored"]+=1
            total["passed"]+=a["passed"]
    print(json.dumps(dict(as_of=datetime.now().astimezone().isoformat(),scopes=[relative(RUN),relative(DEV)],plan=relative(BLIND/"plan.json"),
                          ready_sha256=sha(PACK/"READY.json"),development=dev,summary=summary,tasks=tasks,
                          independent_qualification=qualification_scope),indent=2))

if __name__=="__main__":
    main()

