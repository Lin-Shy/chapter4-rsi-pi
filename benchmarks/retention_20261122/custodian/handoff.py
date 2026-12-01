"""Release only the public views after checking the five existing version identities."""
import os,tempfile
from core import *

OUT=PI/"evidence/replay50-20261122"
ARMS=("parent","C1","R1","C2","R2")
def pid(x):
    return h(json.dumps(x,ensure_ascii=False,separators=(",",":")).encode())
def full():
    a=read(PACK/"ACTIVE.json")
    b=(PACK/"custodian/supplement.dpapi").read_bytes()
    assert h(b)==a["encrypted_sha256"] and h((PACK/"custodian/core.py").read_bytes())==a["oracle_sha256"]
    v=json.loads(win32crypt.CryptUnprotectData(b,None,None,None,1)[1])
    assert h(canon(v["public"]))==a["commitment_sha256"]
    return v
def main():
    a=read(PACK/"ACTIVE.json")
    plan=read(OUT/"plan.json")
    ps=read(OUT/"versions.json")
    lock=h((OUT/"versions.json").read_bytes())
    assert lock==read(OUT/"lock-digest.json")["sha256"] and h((OUT/"plan.json").read_bytes())==a["study_plan_sha256"]
    assert plan["limit"]==50 and plan["eval_primary"]==30 and set(ps["policies"])==set(ARMS)
    assert all(h((OUT/"source"/f).read_bytes())==n for f,n in plan["hashes"].items())
    assert plan["parent"]==ps["policies"]["parent"]
    for arm in ARMS[1:]:
        dec=read(OUT/"events"/(arm+"-decision.json"))
        prop=read(OUT/"events"/(arm+"-proposal.json"))
        assert dec["parent"]==plan["parent_id"] and dec["candidate"]==prop["version"]==pid(ps["policies"][arm])
        assert ps["deployed"][arm]==(arm if dec["accepted"] else "parent")
    p=full()["public"]
    target=OUT/"retention-public"
    if not target.exists():
        assert not list((OUT/"calls").glob("T*.request.json"))
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            folder=Path(tmp)/"payload"
            folder.mkdir()
            for k,obj in p.items():put(folder/(k+".json"),obj)
            os.rename(folder,target)
    assert {f.name for f in target.iterdir()}=={"cases.json","tasks.json"}
    assert all(read(target/(k+".json"))==v for k,v in p.items())
    put(OUT/"handoff.json",dict(version=a["version"],tasks=6,cases=12,arms=5,expected_deliveries=30,
        expected_judgments=60,lock_sha256=lock,commitment_sha256=a["commitment_sha256"],public="retention-public",
        scoring="Maintenance scores all five arms after retention-results-seal.json and custodian-handoff.json."))
    put(PACK/"custodian/lock-pin.json",dict(versions_sha256=lock,plan_sha256=a["study_plan_sha256"],policies={k:pid(v) for k,v in ps["policies"].items()}))
    print("6 inputs, 12 reports handed off to the locked five-arm run")
if __name__=="__main__":main()

