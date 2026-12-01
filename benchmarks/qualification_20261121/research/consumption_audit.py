"""Reconcile locked research arms to sealed judgments and independently replay both CLIs."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from reference import assess

PACK=Path(__file__).resolve().parents[1]
PI=PACK.parents[1]
RUN=PI/"evidence/qual-round-20261121"
BLIND=RUN/"blind"

def read(path):
    return json.loads(path.read_bytes())

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(script,*args):
    return json.loads(subprocess.check_output([sys.executable,"-B",str(script),*map(str,args)]))

def main():
    run(PACK/"qualify.py","verify")
    freeze=read(PACK/"READY.json")
    manifest=read(BLIND/"manifest.json")
    locked=read(RUN/"locked.json")
    assert digest(PACK/"READY.json")==manifest["release"] and digest(RUN/"locked.json")==manifest["locked"]
    seal=read(BLIND/"seal.json")
    assert set(seal)==set(manifest["arms"])
    pub=BLIND/"public-run"
    assert set(p.name for p in pub.iterdir())=={"cases.json","pi_entry.py"}
    for f in pub.iterdir():
        assert digest(f)==freeze["sha256"]["public/"+f.name]
    cases=read(pub/"cases.json")
    evidence={}
    for arm,h in seal.items():
        policy=BLIND/(arm+"-policy.json")
        decisions=BLIND/(arm+"-decisions.json")
        scores=BLIND/(arm+"-score.json")
        assert read(policy)==locked["candidate" if arm=="rejected_shadow" else arm]
        assert digest(decisions)==h
        assert run(pub/"pi_entry.py",pub/"cases.json",policy,PI)==read(decisions)
        assert set(read(decisions))==set(cases)
        assert run(PACK/"qualify.py","score",decisions)==read(scores)
        breakdown={}
        for key,accepted in read(decisions).items():
            truth=assess(cases[key])
            if truth["correct"]:
                kind="correct_with_witness" if "witnesses" in cases[key]["raw"] else "correct_without_witness"
            elif not truth["format"]:
                kind="format_error"
            else:
                kind="+".join(k for k,v in truth["fields"].items() if not v)
            group=breakdown.setdefault(kind,dict(total=0,accepted=0))
            group["total"]+=1
            group["accepted"]+=accepted
        evidence[arm]=dict(policy=policy.relative_to(PI).as_posix(),decisions=decisions.relative_to(PI).as_posix(),
                           score=scores.relative_to(PI).as_posix(),decisions_sha256=h,
                           policy_id=manifest["arms"][arm],score_sha256=digest(scores),metrics=read(scores),
                           maintenance_field_breakdown=breakdown)
    print(json.dumps(dict(release_sha256=manifest["release"],manifest= (BLIND/"manifest.json").relative_to(PI).as_posix(),
                      seal=(BLIND/"seal.json").relative_to(PI).as_posix(),seal_sha256=digest(BLIND/"seal.json"),
                      instances=len(cases),distinct_sources=freeze["source_tables"],arms=evidence,
                      qualification_model_calls=0,replay_matches=True),indent=2))

if __name__=="__main__":
    main()

