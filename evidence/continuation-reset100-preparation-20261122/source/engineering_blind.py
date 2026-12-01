"""Public interface only. Seal all arm artifacts before invoking the independent grade CLI."""
import json
from pathlib import Path
import subprocess
import sys

from engineering_study import HOME, ROOT, Pi, execute, read, record, sha, write

PACK=HOME/"benchmarks/expansion_20261121"
FINAL=ROOT/"blind"
ARMS=("base","A","B")


def freeze():
    ready=read(PACK/"READY.json")
    accepted={x["id"]:x for x in read(PACK/"acceptance.json")}
    groups={}
    for item in ready["tasks"]:
        if item["split"]!="paired_holdout":
            continue
        a=accepted[item["id"]]
        assert a["correct_accepted"] and a["dispatch"] and a["incorrect_rejected"]>=1
        groups.setdefault(item["family"],[]).append(item)
    pool=[]
    for i in range(max(map(len,groups.values()))):
        pool.extend(g[i] for g in groups.values() if i<len(g))
    chosen=pool[:12]
    assert len(chosen)==12 and len({x["family"] for x in chosen})>=3
    FINAL.mkdir()
    for row in chosen:
        assert sha(PACK/row["archive"])==row["sha256"]
        name=row["id"]
        folder=FINAL/"inputs"/name
        folder.parent.mkdir(exist_ok=True)
        subprocess.run([sys.executable,str(PACK/"pack.py"),"dispatch",name,str(folder)],check=True)
        row["public_files"]={p.name:sha(p) for p in sorted(folder.iterdir()) if p.is_file()}
        assert set(row["public_files"])=={"settings.json","records.json","task.json"}
    for f,h in ready["judge_sha256"].items():
        assert sha(PACK/f)==h
    write(FINAL/"plan.json",dict(version=ready["version"],judge=ready["judge_sha256"],source_sha=sha(Path(__file__)),
         tasks=chosen,order=[list(ARMS[i%3:]+ARMS[:i%3]) for i in range(len(chosen))]))


def run():
    plan=read(FINAL/"plan.json")
    assert sha(Path(__file__))==plan["source_sha"]
    deployed=read(ROOT/"events/deployment.json")
    pi=Pi("final")
    outputs={}
    try:
        for row,arms in zip(plan["tasks"],plan["order"]):
            name=row["id"]
            folder=FINAL/"inputs"/name
            for f,h in row["public_files"].items():
                assert sha(folder/f)==h
            task=read(folder/"task.json")
            files={f:(folder/f).read_text(encoding="utf8") for f in sorted(row["public_files"]) if f!="task.json"}
            for arm in arms:
                label=name+"-"+arm
                result=execute(pi,label,deployed[arm],json.dumps(task,ensure_ascii=False),files)
                record(label,result)
                output=FINAL/"outputs"/(label+".json")
                if not output.exists():
                    write(output,result["artifact"])
                assert read(output)==result["artifact"]
                outputs[label]=sha(output)
    finally:
        pi.close()
    if not (FINAL/"seal.json").exists():
        write(FINAL/"seal.json",outputs)
    assert read(FINAL/"seal.json")==outputs and len(outputs)==36


def grade():
    plan,seal=read(FINAL/"plan.json"),read(FINAL/"seal.json")
    assert len(seal)==36
    for file,h in plan["judge"].items():
        assert sha(PACK/file)==h
    grades={}
    for label,h in seal.items():
        output=FINAL/"outputs"/(label+".json")
        assert sha(output)==h
        name=label.split("-")[0]
        completed=subprocess.run([sys.executable,str(PACK/"pack.py"),"grade",name,str(output)],
                                 capture_output=True,text=True,encoding="utf8")
        result=json.loads(completed.stdout)
        assert result["id"]==name and completed.returncode==int(not result["pass"])
        grades[label]=result
    if not (FINAL/"grades.json").exists():
        write(FINAL/"grades.json",grades)
    assert read(FINAL/"grades.json")==grades


if __name__=="__main__":
    {"freeze":freeze,"run":run,"grade":grade}[sys.argv[1]]()
