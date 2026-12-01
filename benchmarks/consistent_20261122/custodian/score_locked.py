"""Score after every task output and decision file has been sealed. No inference."""
from handoff import *
def main():
    p=read(PACK/"custodian/lock-pin.json")
    versions=read(OUT/"versions.json")
    assert digest((OUT/"versions.json").read_bytes())==p["versions_sha256"]
    hand=read(OUT/"custodian-handoff.json")
    sealfile=OUT/"consistent-results-seal.json"
    assert hand["seal_sha256"]==digest(sealfile.read_bytes()) and hand["versions_sha256"]==p["versions_sha256"]
    seal=read(sealfile)
    assert seal["versions_sha256"]==p["versions_sha256"]
    v=vault();validate_suite(v)
    pub=OUT/"consistent-public"
    assert all(read(pub/(k+".json"))==val for k,val in v["public"].items())
    tasks=v["public"]["tasks"];cases=v["public"]["cases"]
    assert set(seal["files"])=={f"{t}-{a}.json" for a in ARMS for t in tasks}|{f"{a}-decisions.json" for a in ARMS}
    folder=OUT/"consistent-results"
    assert all(digest((folder/f).read_bytes())==v for f,v in seal["files"].items())
    import sys
    sys.path.insert(0,str(PI));sys.path.insert(0,str(OUT/"source"))
    from source_view import review
    groups={}
    for arm in ARMS:
        pred=read(folder/(arm+"-decisions.json"))
        assert set(pred)==set(cases) and all(type(x)==bool for x in pred.values())
        role={}
        for k,c in cases.items():
            assert review(c,versions["policies"][arm])["passed"]==pred[k]
            truth=all(assess(c,c["raw"]["artifact"]).values())
            assert truth==v["labels"][k]["correct"]
            role.setdefault(v["labels"][k]["role"],{})["correct" if truth else "wrong"]=pred[k]
        def pair(a,b):
            return dict(correct_flipped=a["correct"]!=b["correct"],wrong_flipped=a["wrong"]!=b["wrong"],
                        both_correct_accepted=a["correct"] and b["correct"],both_wrong_rejected=not(a["wrong"] or b["wrong"]))
        fs={t:assess(c,read(folder/f"{t}-{arm}.json")) for t,c in tasks.items()}
        order=pair(role["anchor"],role["order"]);unit=pair(role["anchor"],role["unit"])
        mass=role["mass"]["correct"] and not role["mass"]["wrong"]
        groups[arm]=dict(acceptance=role,order_pair=order,unit_pair=unit,weighing_discriminated=mass,
                         qualification_endpoint=mass and order["both_correct_accepted"] and order["both_wrong_rejected"],
                         primary_endpoint=all(all(r.values()) for r in fs.values()),
                         task_fields=fs,task_passes=sum(all(r.values()) for r in fs.values()))
    result=dict(groups=groups,deployed=versions["deployed"],lock_sha256=p["versions_sha256"],seal_sha256=hand["seal_sha256"],
                physical_sources=2,task_views=4,qualification_positions=8)
    put(PACK/"custodian/independent-grades.json",result)
    put(OUT/"independent-grades.json",result)
    print(f"Scored {len(ARMS)} checkpoints")
if __name__=="__main__":main()

