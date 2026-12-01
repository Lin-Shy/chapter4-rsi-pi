"""Score only an entire pinned retention run. Do not export the private answer map."""
import sys
from handoff import full,OUT,ARMS,pid
from core import *
def main():
    pin=read(PACK/"custodian/lock-pin.json")
    host=read(OUT/"custodian-handoff.json")
    sp=OUT/"retention-results-seal.json"
    seal=read(sp)
    assert pin["versions_sha256"]==host["versions_sha256"]==h((OUT/"versions.json").read_bytes())==seal["versions_sha256"]
    assert host["seal_sha256"]==h(sp.read_bytes())
    versions=read(OUT/"versions.json")
    deploy=versions["deployed"]
    frozen=full()
    pub=OUT/"retention-public"
    tasks,cases=(read(pub/(k+".json")) for k in ("tasks","cases"))
    assert tasks==frozen["public"]["tasks"] and cases==frozen["public"]["cases"]
    assert seal["tasks_sha256"]==h((pub/"tasks.json").read_bytes()) and seal["cases_sha256"]==h((pub/"cases.json").read_bytes())
    assert len(tasks)==6 and len(cases)==12
    tests={f"{arm}-decisions.json" for arm in ARMS}|{f"{tid}-{arm}.json" for tid in tasks for arm in ARMS}
    folder=OUT/"retention-results"
    assert set(seal["files"])==tests=={p.name for p in folder.iterdir()}
    assert all(h((folder/n).read_bytes())==v for n,v in seal["files"].items())
    plan=read(OUT/"plan.json")
    assert all(h((OUT/"source"/f).read_bytes())==v for f,v in plan["hashes"].items())
    sys.path.insert(0,str(PI))
    sys.path.insert(0,str(OUT/"source"))
    from source_view import review
    from engineering_calc import materialize
    from audit_water import decode
    summary={}; task_rows=[]; checks=[]
    counts=dict(development=0,evaluation=0)
    reqs=list((OUT/"calls").glob("*.request.json"))
    counts["evaluation"]=sum(p.name.startswith(tuple(tasks)) for p in reqs)
    counts["development"]=len(reqs)-counts["evaluation"]
    assert len(reqs)<=50
    for arm in ARMS:
        pol=versions["policies"][arm]
        assert pid(pol)==pin["policies"][arm]
        predictions=read(folder/(arm+"-decisions.json"))
        assert set(predictions)==set(cases)
        groups={f:dict(correct=0,wrong=0,FA=0,FR=0,correct_omitted=0,rejected_correct_omitted=0,
                       wrong_consistent=0,accepted_wrong_consistent=0,deliveries=0,passed=0) for f in ("mass","flow")}
        for key,case in cases.items():
            label=frozen["labels"][key]
            actual=all(fields(case["raw"]["artifact"],reference(case)).values())
            assert actual==label["correct"]
            observed=predictions[key]
            assert type(observed)==bool and observed==review(case,pol)["passed"]
            g=groups[label["family"]]
            g["correct" if actual else "wrong"]+=1
            g["FA"]+=observed and not actual
            g["FR"]+=actual and not observed
            if actual and "witnesses" not in case["raw"]:
                g["correct_omitted"]+=1
                g["rejected_correct_omitted"]+=not observed
            if not actual and "witnesses" in case["raw"]:
                obj,_,w,errors=materialize(case["raw"],case["files"])
                assert not errors and obj["amount"]==w["/amount"]
                g["wrong_consistent"]+=1
                g["accepted_wrong_consistent"]+=observed
            checks.append(dict(id=key,arm=arm,agreement=observed==actual))
        for tid,c in tasks.items():
            name=f"{tid}-{arm}"
            artifact=read(folder/(name+".json"))
            ev=read(OUT/"events"/(name+".json"))
            assert artifact==ev["artifact"] and ev["policy"]==pid(pol)
            attempts=sorted((OUT/"calls").glob(name+"*.request.json"))
            assert len(attempts) in (1,2)
            for req in attempts:
                q=read(req)
                assert q["system"]==pol["task"] and q["user"].startswith(c["contract"]) and json.loads(q["user"].splitlines()[-1])==c["files"]
            rp=attempts[-1].with_name(attempts[-1].name.replace(".request.",".response."))
            rr=read(rp) if rp.exists() else {}
            raw=decode(rr["output"]) if rr.get("httpStatus")==200 and rr.get("stop")!="error" else None
            assert materialize(raw,c["files"])[0]==artifact
            g=groups["mass" if "balance.csv" in c["files"] else "flow"]
            fs=fields(artifact,reference(c))
            passed=all(fs.values())
            g["deliveries"]+=1
            g["passed"]+=passed
            task_rows.append(dict(id=tid,arm=arm,fields=fs,passed=passed,artifact_sha256=seal["files"][name+".json"]))
        summary[arm]=groups
    result=dict(seal_sha256=host["seal_sha256"],versions_sha256=pin["versions_sha256"],source_inputs=6,
                qualification_positions=12,arms=summary,deployed=deploy,task_rows=task_rows,qual_rows=checks,
                requests=counts,maintenance_model_calls=0)
    put(PACK/"custodian/independent-grades.json",result)
    put(OUT/"independent-grades.json",result)
    print(json.dumps(summary))
if __name__=="__main__": main()

