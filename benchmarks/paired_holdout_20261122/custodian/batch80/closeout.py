"""Link all sealed returns to the requests, reproduce source transformations, grade once."""
import hashlib,json,subprocess,sys
from pathlib import Path
from issue import HOME,PACK,PI,OUT,RUN,read,sha,policy_id,store

def main():
    pin=read(HOME/"version-pin.json")
    versions=pin["versions_sha256"]
    assert sha(RUN/"versions.json")==versions and sha(OUT/"plan.json")==pin["plan_sha256"]
    assert read(OUT/"pre-run-version-lock.json")["sha256"]==versions
    seal=RUN/"results-seal.json"
    seal_pin=sha(seal)
    import time
    handoff=OUT/"custodian-handoff.json"
    for _ in range(40):
        if handoff.exists():
            break
        time.sleep(0.25)
    posted=read(handoff)
    assert posted["versions_sha256"]==versions and posted["seal_sha256"]==seal_pin
    index=read(seal)
    assert index["versions_sha256"]==versions and len(index["rows"])==36
    plan=read(OUT/"plan.json")
    for f,h in plan["hashes"].items():
        assert sha(OUT/"source"/f)==h
    sys.path.insert(0,str(OUT/"source"))
    from engineering_calc import materialize
    from audit_water import decode
    from source_view import review
    checks={}
    budget_calls=list((OUT/"calls").glob("*.request.json"))
    assert len(budget_calls)<=80
    versions_obj=read(RUN/"versions.json")["policies"]
    receipts={}
    for row in index["rows"]:
        n,arm=row["slot"],row["arm"]
        label=f"final-{n:02}-{arm}"
        base=RUN/f"slot-{n:02}"/arm
        policy=versions_obj[arm]
        tries=[p for p in [OUT/"calls"/(label+".request.json"),OUT/"calls"/(label+"-retry.request.json")] if p.exists()]
        artifact=RUN/row["file"]
        assert sha(artifact)==row["sha256"]
        if not tries:
            assert row["status"]=="missing"
            checks[label]=dict(requests=0,missing=True)
            continue
        files={f:(base/f).read_bytes().decode("utf-8-sig") for f in ["settings.json","records.json"]}
        task=json.loads((base/"task.json").read_bytes())
        resp={}
        for req in tries:
            q=read(req)
            contract,_,tail=q["user"].partition("\n")
            assert q["system"]==policy["task"] and json.loads(contract)==task and json.loads(tail.rsplit("\n",1)[1])==files
            response=req.with_name(req.name.replace(".request.",".response."))
            resp=read(response) if response.exists() else {}
            if resp and "sent" in resp:
                assert [m["content"] for m in resp["sent"]["messages"]]==[q["system"],q["user"]]
            receipts[req.name]=dict(request=sha(req),response=sha(response) if response.exists() else None)
        event=read(OUT/"events"/(label+".json"))
        assert event["policy"]==policy_id(policy)==pin["policies"][arm]
        raw=decode(resp.get("output","")) if resp.get("httpStatus")==200 and resp.get("stop")!="error" else None
        computed=materialize(raw,files)[0]
        assert computed==event["artifact"]
        case=dict(contract=contract,settings=json.loads(files["settings.json"]),files=files,raw=raw)
        assert review(case,policy)==event["verdict"]
        if row["status"]=="missing":
            assert not resp.get("output","").strip() or resp.get("stop")=="error"
        elif isinstance(computed,dict):
            assert json.loads(artifact.read_bytes())==computed
        else:
            assert artifact.read_bytes()==resp["output"].encode()
        checks[label]=dict(requests=len(tries),event_sha256=sha(OUT/"events"/(label+".json")),validator_accepted=event["verdict"]["passed"])
    assert sum(x["requests"] for x in checks.values())==len([p for p in budget_calls if p.name.startswith("final-")])
    store(HOME/"seal-pin.json",dict(seal_sha256=seal_pin,versions_sha256=versions,request_digests=receipts))
    scoring=read(PACK/"SCORING_INTERFACE.json")
    assert sha(PACK/"READY.json")==scoring["ready_sha256"] and all(sha(PACK/f)==h for f,h in scoring["files"].items())
    grades=HOME/"grades.json"
    if not grades.exists():
        subprocess.run([sys.executable,"-B",str(PACK/"custodian/score_results.py"),str(RUN),
                        "--versions-sha256",versions,"--seal-sha256",seal_pin,"--output",str(grades)],check=True)
    g=read(grades)
    assert g["seal_sha256"]==seal_pin and g["versions_sha256"]==versions
    assert len(g["rows"])==36 and g["overall"]["denominator"]==36
    store(OUT/"independent-grades.json",g)
    summary=dict(requests=len(budget_calls),dev=sum(p.name.startswith("dev-") for p in budget_calls),
                 final=sum(p.name.startswith("final-") for p in budget_calls),maintenance_requests=0,seal_sha256=seal_pin,
                 released_grade_sha256=sha(OUT/"independent-grades.json"),rows=checks,arms=g["arms"],overall=g["overall"])
    store(HOME/"consumption.json",summary)
    print(json.dumps({k:v for k,v in summary.items() if k!="rows"}))
if __name__=="__main__":
    main()

