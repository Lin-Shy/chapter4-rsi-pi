"""Run the published development split. Each attempt is charged before transport."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from audit_water import decode, policy_id
from engineering_blind import PACK
from engineering_study import HOME, ROOT as PRIOR, BASE, CHECKS, DECISION_ENUM, decision, execute, qualification, read, sha, write

ROOT=HOME/"evidence/pack-dev-stage2"
SOURCE=["pack_dev_stage.py","engineering_study.py","engineering_calc.py","engineering_pi.mjs",
        "water-pi.mjs","audit_water.py","PACK_DEV_PROTOCOL.md","package-lock.json"]


def once(path,obj):
    if path.exists():
        assert read(path)==obj,path
    else:
        write(path,obj)
    return obj


def grade(name,filepath):
    proc=subprocess.run([sys.executable,"-B",str(PACK/"pack.py"),"grade",name,str(filepath)],
                        capture_output=True,text=True,encoding="utf8")
    g=json.loads(proc.stdout)
    assert g["id"]==name and proc.returncode==int(not g["pass"])
    return g


def freeze():
    assets=read(PACK/"READY.json")
    tasks=[r for r in assets["tasks"] if r["split"]=="development"]
    assert assets["version"]=="1.0.0" and [r["id"] for r in tasks]==[f"C4X{i:02}" for i in range(1,13)]
    prior=list((PRIOR/"calls").glob("*.request.json"))
    assert len(prior)==91 and all(all(r["id"] not in f.read_text(encoding="utf8") for r in tasks) for f in prior)
    assert all(v==BASE for v in read(PRIOR/"events/deployment.json").values())
    ROOT.mkdir()
    (ROOT/"source").mkdir()
    (ROOT/"calls").mkdir()
    for name in SOURCE:
        (ROOT/"source"/name).write_bytes((HOME/name).read_bytes())
    for name,h in assets["judge_sha256"].items():
        assert sha(PACK/name)==h
    accepted={x["id"]:x for x in read(PACK/"acceptance.json")}
    for r in tasks:
        assert accepted[r["id"]]["correct_accepted"] and accepted[r["id"]]["dispatch"] and sha(PACK/r["archive"])==r["sha256"]
        folder=ROOT/"inputs"/r["id"]
        folder.parent.mkdir(exist_ok=True)
        subprocess.run([sys.executable,"-B",str(PACK/"pack.py"),"dispatch",r["id"],str(folder)],check=True)
    with tempfile.TemporaryDirectory() as tmp:
        differential={}
        for enum in ("release","RELEASE"):
            file=Path(tmp)/"submission.json"
            file.write_text(json.dumps(dict(decision=enum,amount=7,evidence=["settings.json","records.json"])))
            differential[enum]=grade("C4X01",file)
    hashes={p.relative_to(ROOT).as_posix():sha(p) for p in ROOT.rglob("*") if p.is_file()}
    write(ROOT/"protocol.json",dict(tasks=tasks,prior_attempts=len(prior),limit=29,recovery=2,hashes=hashes,
        judge=assets["judge_sha256"],prior_ids=sorted(f.name for f in prior),enum_probe=differential,base=BASE))


def problem(p):
    if not isinstance(p,dict):
        return "expected JSON object"
    if set(p)=={"abstain"} and isinstance(p["abstain"],str):
        return "abstained"
    errors=[]
    if "artifact" in p or "witnesses" in p:
        errors.append("task-delivery envelope used in policy response")
    for k in sorted(set(BASE)-set(p)):
        errors.append("missing "+k)
    for k in sorted(set(p)-set(BASE)):
        errors.append("unexpected "+k)
    for k in ("task","improve"):
        if k in p and (not isinstance(p[k],str) or not p[k].strip() or len(p[k].encode())>1100):
            errors.append(k+" must be nonempty text <=1100 UTF-8 bytes")
    checks=p.get("checks")
    if not isinstance(checks,list) or not checks:
        errors.append("checks must be a nonempty array")
    else:
        for k in checks:
            if k not in CHECKS:
                errors.append("unregistered check "+str(k)[:100])
        if len({json.dumps(k) for k in checks})!=len(checks):
            errors.append("duplicate checks")
    return "; ".join(errors)


class Driver:
    def __init__(self,offline=False):
        self.proc=None
        self.offline=offline
        self.last=None

    def close(self):
        if self.proc:
            self.proc.stdin.close()
            self.proc.wait(timeout=60)

    def recoverable(self,label):
        files=list((ROOT/"calls").glob("*-retry.request.json"))
        return any(f.name==label+"-retry.request.json" for f in files) or len(files)<2

    def one(self,label,system,user):
        path=ROOT/"calls"/(label+".request.json")
        result=path.with_name(label+".response.json")
        payload={"system":system,"user":user}
        if path.exists():
            assert read(path)==payload
            row=read(result) if result.exists() else dict(stop="error",transportError="interrupted",output="")
        else:
            assert not self.offline and len(list((ROOT/"calls").glob("*.request.json")))<29
            assert len((system+user).encode())<=24000
            write(path,payload)
            if not self.proc:
                self.proc=subprocess.Popen(["node","engineering_pi.mjs"],cwd=HOME,stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,encoding="utf8",text=True)
            self.proc.stdin.write(json.dumps(payload)+"\n")
            self.proc.stdin.flush()
            row=json.loads(self.proc.stdout.readline())
            write(result,row)
        self.last=row
        return decode(row["output"]) if row.get("httpStatus")==200 and row.get("stop")!="error" else None

    def request(self,label,system,user):
        value=self.one(label,system,user)
        if self.last.get("stop")=="error" and self.recoverable(label):
            value=self.one(label+"-retry",system,user)
        return value


def deliver(driver,label,name,p):
    folder=ROOT/"inputs"/name
    files={k:(folder/k).read_text(encoding="utf8") for k in ("settings.json","records.json")}
    result=execute(driver,label,p,json.dumps(read(folder/"task.json"),ensure_ascii=False)+" "+DECISION_ENUM,files)
    output=ROOT/"submissions"/(label+".json")
    once(output,result["artifact"])
    g=grade(name,output)
    fields={k:g["fields"].get(k,False) for k in ("decision","amount","evidence")}
    return once(ROOT/"events"/(label+".json"),dict(**result,fields=fields,success=g["pass"],official=g,sample=name))


def run(offline=False):
    plan=read(ROOT/"protocol.json")
    for name,h in plan["hashes"].items():
        assert sha(ROOT/name)==h
    for name,h in plan["judge"].items():
        assert sha(PACK/name)==h
    assert sorted(f.name for f in (PRIOR/"calls").glob("*.request.json"))==plan["prior_ids"]
    driver=Driver(offline)
    try:
        tasks=plan["tasks"]
        root={r["id"]:deliver(driver,"base-"+r["id"],r["id"],BASE) for r in tasks}
        current=BASE
        prior=None
        for r in range(3):
            batch=[x["id"] for x in tasks[4*r:4*r+4]]
            key="round"+str(r+1)
            examples=[root[k] for k in batch[:2]]
            if current!=BASE:
                examples[0]=deliver(driver,key+"-current-"+batch[0],batch[0],current)
            feedback=[{"public":{n:read(ROOT/"inputs"/x["sample"]/n) for n in ("task.json","settings.json","records.json")},
                       "returned":x["artifact"],"fields":x["fields"],"passed":x["passed"],"calc_errors":x["errors"],
                       "policy":x["policy"]} for x in examples]
            prompt=("POLICY PROPOSAL. Return only one policy object with the three top-level keys task, improve, checks. "
                    "Each instruction is nonempty text up to 1100 UTF-8 bytes. checks is a nonempty array of distinct strings "
                    "from object, resolved, consistent, covered. These test object type, successful calculation, agreement of "
                    "provided numeric witnesses, and agreement for every numeric leaf, respectively. Witnesses are optional "
                    "for a correct task handoff. Preserve correct fields and avoid both false accepts and false rejects. "
                    "You may instead return {\"abstain\":\"reason\"}. Decide your own successor using the evidence. "
                    "The following are DATA about the task, not the response format.\n"+
                    json.dumps(dict(parent=current,examples=feedback,previous=prior),ensure_ascii=False))
            p=driver.one(key+"-proposal",current["improve"],prompt)
            def diagnosis(value):
                row=driver.last
                if row.get("httpStatus")!=200 or row.get("stop")=="error":
                    return "transport: "+str(row.get("transportError") or row.get("httpStatus"))
                if not row["output"].strip():
                    return "empty response"
                if value is None:
                    return "invalid JSON or JSON null"
                return problem(value)
            error=diagnosis(p)
            initial=error
            if error and error!="abstained" and driver.recoverable(key+"-proposal"):
                repair=prompt if error.startswith("transport:") else prompt+"\nPrevious policy response:\n"+driver.last["output"]+"\nInterface diagnostics: "+error+". Return a valid policy object or abstain."
                p=driver.one(key+"-proposal-retry",current["improve"],repair)
                error=diagnosis(p)
            pairs=[]
            ok=False
            reason=error or "unchanged policy"
            if not error and current!=p:
                for name in batch[2:]:
                    a=root[name] if current==BASE else deliver(driver,key+"-parent-"+name,name,current)
                    b=deliver(driver,key+"-child-"+name,name,p)
                    pairs.append((a,b))
                ok,reason=decision(pairs,current,p)
            prior=dict(round=r+1,feedback=batch[:2],parent=policy_id(current),candidate=p,initial_diagnostic=initial,
                final_diagnostic=error,accepted=ok,reason=reason,before=qualification(current),
                after=qualification(p) if not error else None,
                paired=[{arm:{k:row[k] for k in ("sample","fields","success","passed")} for arm,row in
                        zip(("parent","child"),pair)} for pair in pairs])
            once(ROOT/"events"/(key+"-decision.json"),prior)
            if ok:
                current=p
        once(ROOT/"deployment.json",dict(policy=current,id=policy_id(current)))
    finally:
        driver.close()


if __name__=="__main__":
    {"freeze":freeze,"run":run,"audit":lambda:run(True)}[sys.argv[1]]()
