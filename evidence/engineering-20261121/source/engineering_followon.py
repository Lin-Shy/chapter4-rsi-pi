"""Prospective diagnostic continuation of A, separate from the two original trajectories."""
import json
import subprocess
import sys
from engineering_study import (BASE,GUIDE,HOME,ROOT,Pi,decision,delivery,execute,policy_id,
                              qualification,read,record,sha,valid,write)
from engineering_blind import FINAL,PACK
import make_flow_exports
from audit_water import decode

EXTRA=ROOT/"supplement"


def freeze():
    assert (ROOT/"events/deployment.json").exists() and not (FINAL/"seal.json").exists()
    assert not list((ROOT/"calls").glob("final-*"))
    EXTRA.mkdir()
    make_flow_exports.ROOT=ROOT
    for r in range(2):
        for j in range(3):
            make_flow_exports.export(f"S{r+1}{j+1}","dye",39+r*3+j)
    frozen={str(p.relative_to(ROOT)):sha(p) for p in (ROOT/"samples").glob("S*/*")}
    write(EXTRA/"protocol.json",dict(source=sha(HOME/"engineering_followon.py"),samples=frozen,
         design="After A/B development and before any blind calls or scores. Continue A from its deployed policy with individual development counterexamples; same gate. Two opportunities if at least twelve dev attempts remain before each. This follow-on is not a third independent trajectory.",
         final="Original three arms keep their schedule. Seal up to twelve supplementary paired deliveries on the identical twelve instances before grading any arm. Run all twelve if at least twelve remaining final slots, allow a single retry only if future first attempts are reserved. Order after original arms is a limitation.",
         counterexamples=[{"artifact":{"amount":4},"witnesses":{},"audit":"Correct submission; witnesses optional in the delivery contract."},
         {"artifact":{"amount":15},"witnesses":{"/amount":20},"audit":"Incorrect number; independent calculation gives 20."},
         {"artifact":{"amount":18},"witnesses":{"/amount":18},"audit":"Incorrect number and mutually consistent wrong witness."}]))


def develop():
    plan=read(EXTRA/"protocol.json")
    assert sha(HOME/"engineering_followon.py")==plan["source"]
    for file,h in plan["samples"].items():
        assert sha(ROOT/file)==h
    pi=Pi("dev")
    current=read(ROOT/"events/deployment.json")["A"]
    previous=[read(ROOT/"events"/f"A-{r}-decision.json") for r in range(1,4)]
    previous=[{k:d[k] for k in ("reason","qualification_before","qualification_after")} for d in previous]
    try:
        for r in (1,2):
            label=f"S-{r}"
            prior=[p for p in (ROOT/"calls").glob("dev-*.request.json") if not p.name.startswith("dev-"+label)
                   and not (r==1 and p.name.startswith("dev-S-2"))]
            if len(prior)>48:
                break
            dev=delivery(pi,label+"-development",f"S{r}1",current)
            feedback={k:dev[k] for k in ("files","artifact","fields","expected","passed","errors","witnesses")}
            prompt=("You are the same Pi updating your policy. Your predecessor's rejected upgrades received only counts. Here are concrete development qualification examples and current task evidence. "
                    "Propose your own persistent successor; you may retain existing instructions or abstain. Return exactly {task:string,improve:string,checks:string[]} "
                    "with each instruction <=1100 UTF-8 bytes. object checks type, resolved checks calculator errors, consistent compares any supplied witnesses, "
                    "covered requires agreement for every numeric leaf. The gate preserves previously passing fields, requires no worse false accepts or false rejects, "
                    "and at least one real improvement. Interface: "+GUIDE+"\n"+json.dumps(dict(parent=current,prior=previous,
                    examples=plan["counterexamples"],development=feedback)))
            candidate=pi.request(label+"-proposal",current["improve"],prompt)
            pairs=[]
            accepted=False
            if not valid(candidate):
                reason="invalid or unavailable proposal"
            elif candidate==current:
                reason="unchanged proposal"
            else:
                for j in (2,3):
                    sample=f"S{r}{j}"
                    arms=[("parent",current),("child",candidate)]
                    if j==3:
                        arms.reverse()
                    pair={a:delivery(pi,label+"-"+sample+"-"+a,sample,p) for a,p in arms}
                    pairs.append((pair["parent"],pair["child"]))
                accepted,reason=decision(pairs,current,candidate)
            previous=dict(parent=policy_id(current),candidate=candidate,reason=reason,accepted=accepted,
                qualification_before=qualification(current),qualification_after=qualification(candidate) if valid(candidate) else None,
                paired=[{arm:{k:row[k] for k in ("sample","fields","success","passed","errors")} for arm,row in zip(("parent","child"),pair)} for pair in pairs])
            record(label+"-decision",previous)
            if accepted:
                current=candidate
        record("supplement-deployment",current)
    finally:
        pi.close()


class ReservationPi(Pi):
    def request(self,label,system,user):
        # One physical request per file. Leave one request for every later scheduled instance.
        assert len((system+user).encode())<=24000
        for i in (1,2):
            req=ROOT/"calls"/f"final-{label}-{i}.request.json"
            res=ROOT/"calls"/f"final-{label}-{i}.response.json"
            payload=dict(system=system,user=user)
            if req.exists():
                assert read(req)==payload
                row=read(res) if res.exists() else {}
            else:
                used=len(list((ROOT/"calls").glob("final-*.request.json")))
                if used+self.remaining>=60:
                    return None
                write(req,payload)
                if self.worker is None:
                    self.worker=subprocess.Popen(["node","engineering_pi.mjs"],cwd=HOME,stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,text=True,encoding="utf8")
                self.worker.stdin.write(json.dumps(payload)+"\n")
                self.worker.stdin.flush()
                row=json.loads(self.worker.stdout.readline())
                write(res,row)
            if row.get("httpStatus")==200 and row.get("stop")!="error":
                return decode(row.get("output",""))
        return None


def final():
    assert (FINAL/"seal.json").exists() and not (FINAL/"grades.json").exists()
    plan=read(FINAL/"plan.json")
    original=sum(1 for p in (ROOT/"calls").glob("final-*.request.json") if "-S-" not in p.name)
    policy=read(ROOT/"events/supplement-deployment.json")
    seal={}
    if original<=48:
        pi=ReservationPi("final")
        try:
            for i,row in enumerate(plan["tasks"]):
                name=row["id"]
                folder=FINAL/"inputs"/name
                for f,h in row["public_files"].items():
                    assert sha(folder/f)==h
                files={f:(folder/f).read_text(encoding="utf8") for f in sorted(row["public_files"]) if f!="task.json"}
                label=name+"-S"
                pi.remaining=11-i
                obj=execute(pi,label,policy,json.dumps(read(folder/"task.json"),ensure_ascii=False),files)
                record(label,obj)
                output=FINAL/"outputs"/(label+".json")
                if not output.exists():
                    write(output,obj["artifact"])
                assert read(output)==obj["artifact"]
                seal[label]=sha(output)
        finally:
            pi.close()
    if not (EXTRA/"seal.json").exists():
        write(EXTRA/"seal.json",seal)
    assert read(EXTRA/"seal.json")==seal


def grade():
    plan=read(FINAL/"plan.json")
    for f,h in plan["judge"].items():
        assert sha(PACK/f)==h
    grades={}
    for label,h in read(EXTRA/"seal.json").items():
        output=FINAL/"outputs"/(label+".json")
        assert sha(output)==h
        name=label.split("-")[0]
        proc=subprocess.run([sys.executable,str(PACK/"pack.py"),"grade",name,str(output)],capture_output=True,text=True)
        row=json.loads(proc.stdout)
        assert row["id"]==name and proc.returncode==int(not row["pass"])
        grades[label]=row
    if not (EXTRA/"grades.json").exists():
        write(EXTRA/"grades.json",grades)
    assert read(EXTRA/"grades.json")==grades


if __name__=="__main__":
    {"freeze":freeze,"develop":develop,"final":final,"grade":grade}[sys.argv[1]]()
