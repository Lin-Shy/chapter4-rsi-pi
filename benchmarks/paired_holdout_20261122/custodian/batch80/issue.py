"""Verify the pre-budget protocol pins and both accepted lineages before local permit handoff."""
import base64,hashlib,json,os,tempfile
from datetime import datetime
from pathlib import Path
import win32crypt

HOME=Path(__file__).resolve().parent
PACK=HOME.parents[1]
PI=PACK.parents[1]
OUT=PI/"evidence/paired80-20261122"
RUN=OUT/"RUN"
def read(path):
    return json.loads(path.read_bytes())
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def policy_id(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def store(path,obj):
    data=json.dumps(obj,indent=2).encode()
    if path.exists():
        if path.read_bytes()!=data:
            raise ValueError("Existing handoff artifact differs")
    else:
        with path.open("xb") as out:
            out.write(data)

def main():
    ready=read(PACK/"READY.json")
    lock=read(RUN/"versions.json")
    plan=read(OUT/"plan.json")
    version=sha(RUN/"versions.json")
    assert read(HOME/"plan-pin.json")["plan_sha256"]==sha(OUT/"plan.json")
    assert plan["ready"]==ready and plan["scoring"]==read(PACK/"SCORING_INTERFACE.json")
    assert all(sha(OUT/"source"/f)==sha(PI/f)==h for f,h in plan["hashes"].items())
    assert read(HOME/"prelock.json")["protocol_sha256"]==plan["hashes"]["PAIRED80_PROTOCOL.md"]
    assert (lock["release"],lock["commitment"],lock["dispatcher"])==(ready["release"],ready["commitment_sha256"],ready["dispatch_sha256"])
    assert read(OUT/"pre-run-version-lock.json")==dict(sha256=version,release=ready["release"])
    assert set(lock["policies"])=={"base","A","B"} and lock["policies"]["base"]==plan["seed"]
    dev_calls=list((OUT/"calls").glob("dev-*.request.json"))
    assert 36<=len(dev_calls)<=40
    decisions={}
    for arm in ("A","B"):
        current=plan["seed"]
        for i in range(1,4):
            path=OUT/"events"/f"dev-{arm}{i}-decision.json"
            row=read(path)
            assert row["parent"]==policy_id(current) and len(row["paired"])==2
            if row["accepted"]:
                assert not row["reason"] and policy_id(row["proposed"])==row["candidate"]
                current=row["proposed"]
            decisions[path.name]=sha(path)
        assert current==lock["policies"][arm]
    marker=HOME/"version-pin.json"
    if not marker.exists():
        assert not list((OUT/"calls").glob("final-*.request.json"))
        assert not list(RUN.glob("slot-*")) and not (RUN/"results").exists()
    store(marker,dict(versions_sha256=version,plan_sha256=sha(OUT/"plan.json"),decisions=decisions,
                      policies={arm:policy_id(p) for arm,p in lock["policies"].items()},development_requests=len(dev_calls)))
    vault=json.loads(win32crypt.CryptUnprotectData((PACK/"custodian/bundle.dpapi").read_bytes(),None,None,None,1)[1])
    assert vault["release"]==ready["release"]
    folder=PI/".runs"/"paired80-permits"
    folder.parent.mkdir(exist_ok=True)
    permits={f"{i:02}.json":vault["tokens"][str(i)] for i in range(1,13)}
    for filename,v in permits.items():
        assert sha(PACK/"blobs"/filename.replace(".json",".bin"))==v["sha256"]
    if not folder.exists():
        with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
            stage=Path(temp)/"permits"
            stage.mkdir()
            for f,v in permits.items():store(stage/f,v)
            os.rename(stage,folder)
    assert all(read(folder/f)==v for f,v in permits.items())
    store(OUT/"permit-handoff.json",dict(ready=True,release=ready["release"],versions_sha256=version,
          slots=12,permit_directory=str(folder),filename_pattern="NN.json",transport="send the permit filepath on stdin; do not include contents in model messages"))
    print("Released 12 slot permits for verified lock",version)

if __name__=="__main__":
    main()

