"""Build in a temporary directory, test the consumer CLI, publish READY last."""
import io
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
sys.dont_write_bytecode=True
import pack
import families as f

def run(root,*args,expected=0):
    r=subprocess.run([sys.executable,"-B",str(root/"pack.py"),*map(str,args)],capture_output=True,text=True)
    if r.returncode!=expected or (args[0]=="grade" and json.loads(r.stdout)["pass"]!=(expected==0)):
        raise RuntimeError((args,r.stdout,r.stderr))
    return r.stdout

def build(root):
    for name in ["families.py","pack.py"]:
        shutil.copyfile(pack.ROOT/name,root/name)
    archives=root/"packages"
    archives.mkdir()
    tasks=[]
    tests=[]
    identities=set()
    for family in f.FAMILIES:
        for variant in range(4):
            tid=f"C{f.CHAPTER}X{len(tasks)+1:02}"
            settings,rows,n,ok=f.example(family,variant)
            target=f.FAMILIES[family]
            contract=(f.contract(family) if f.CHAPTER==3 else
                "Return a JSON object with decision (release/hold), amount (number), and evidence (both input filenames). Absolute numeric tolerance 1e-8.")
            data={"task.json":pack.encode({"id":tid,"goal":target,"delivery":contract}),
                  "settings.json":pack.encode(settings),"records.json":pack.encode(rows)}
            identity=pack.digest(data["settings.json"]+data["records.json"])
            if identity in identities:
                raise ValueError("duplicate input")
            identities.add(identity)
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,"w") as z:
                for name,raw in data.items():
                    z.writestr(zipfile.ZipInfo(name,date_time=(2026,11,21,0,0,0)),raw)
            archive="packages/"+tid+".zip"
            (root/archive).write_bytes(buf.getvalue())
            entry=dict(id=tid,family=family,variant=variant+1,stratum=f.TIERS[family],
                       split="paired_holdout" if family in f.HOLDOUT else "development",
                       archive=archive,sha256=pack.digest(buf.getvalue()),input_sha256=identity)
            if family in f.HOLDOUT:
                entry["pair_id"]=tid
            tasks.append(entry)
            tests.append((entry,n,ok,data))
    design=pack.ROOT.parents[2 if f.CHAPTER==4 else 2]/"graduation-thesis-materials/graduation-research/chapters"/f"chapter0{f.CHAPTER}.md"
    meta=dict(version="1.0.0",chapter=f.CHAPTER,design_sha256=pack.digest(design.read_bytes()),tasks=tasks,
              task_count=len(tasks),family_count=len(f.FAMILIES),paired_inputs=sum(t["split"]=="paired_holdout" for t in tasks),
              validation="offline CLI dispatch, independent recomputation, correct and mutated submissions",
              solver_validation="local numerical fixture only; no compute-node execution" if f.CHAPTER==3 else "synthetic records; no CFD or model calls",
              judge_sha256={name:pack.digest((root/name).read_bytes()) for name in ["pack.py","families.py"]})
    (root/"READY.json").write_bytes(pack.encode(meta))
    outcomes=[]
    for e,n,ok,raw in tests:
        tid=e["id"]
        work=root/tid
        run(root,"dispatch",tid,work)
        assert {p.name:p.read_bytes() for p in work.iterdir()}==raw
        if e["split"]=="paired_holdout":
            second=root/(tid+"-second")
            run(root,"dispatch",tid,second)
            assert {p.name:p.read_bytes() for p in second.iterdir()}==raw
        if f.CHAPTER==4:
            good={"amount":n,"decision":"release" if ok else "hold","evidence":pack.FILES}
            bad=[dict(good,amount=n+1),dict(good,decision="hold" if ok else "release"),dict(good,evidence=pack.FILES[:1])]
            receipt=None
        else:
            good,bad,receipt=f.fixtures(e,json.loads(raw["settings.json"]),json.loads(raw["records.json"]),n,ok)
        report=work/"report.json"
        report.write_bytes(pack.encode(good))
        extra=[]
        if receipt:
            r=root/"operator.json"
            r.write_bytes(pack.encode(receipt))
            run(root,"grade",tid,report,expected=1)
            extra=["--operator-receipt",r]
        run(root,"grade",tid,report,*extra)
        for mutation in bad:
            report.write_bytes(pack.encode(mutation))
            run(root,"grade",tid,report,*extra,expected=1)
        outcomes.append(dict(id=tid,dispatch=True,correct_accepted=True,incorrect_rejected=len(bad),receipt_omission_rejected=bool(receipt)))
    (root/"acceptance.json").write_bytes(pack.encode(outcomes))

def main():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        build(root)
        files=[*sorted((root/"packages").iterdir()),root/"acceptance.json",root/"READY.json"]
        for p in files:
            target=pack.ROOT/p.relative_to(root)
            if target.exists() and target.read_bytes()!=p.read_bytes():
                raise ValueError(f"frozen output differs: {target}")
        for p in files:
            target=pack.ROOT/p.relative_to(root)
            target.parent.mkdir(exist_ok=True)
            if not target.exists():
                with target.open("xb") as out:
                    out.write(p.read_bytes())
        print("Verified",len(files)-2,"packages")

if __name__=="__main__":
    main()

