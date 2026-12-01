"""Offline confirmation of the transport budget, source-based labels and blind seal."""
from collections import Counter
import csv
from decimal import Decimal
import io
import json

from audit_engineering import allows
from engineering_study import policy_id,read
from qual_round import ROOT,run
from qual_round_blind import OUT,evaluate


def audit():
    run(offline=True)
    evaluate()
    locked=read(ROOT/"locked.json")
    protocol=read(ROOT/"protocol.json")
    counts=Counter()
    ids=set()
    requests={}
    for q in sorted((ROOT/"calls").glob("*.request.json")):
        label=q.name.removesuffix(".request.json")
        req=read(q)
        result=read(q.with_name(label+".response.json"))
        assert result["calls"]==1 and result["session"] not in ids
        ids.add(result["session"])
        assert result["sent"]["model"]=="deepseek-v4.1-flash" and result["sent"]["max_tokens"]==1200
        assert [m["content"] for m in result["sent"]["messages"]]==[req["system"],req["user"]]
        assert not any(f"C4X{n}" in req["user"] for n in range(13,25))
        requests[label]=req
        counts.update(attempts=1,responded=int(result["stop"]!="error"),retry=int(label.endswith("-retry")),
                      input=result["usage"]["input"],output=result["usage"]["output"],
                      cache=result["usage"]["cacheRead"],ms=result["ms"])
    assert requests["proposal"]["system"]==locked["parent"]["improve"]
    assert counts["attempts"]<=10 and counts["retry"]<=2 and 110+counts["attempts"]<=120
    for name,policy in (("parent",locked["parent"]),("candidate",locked["candidate"])):
        result=locked[name+"_qualification"]
        if result is None:
            continue
        fa=fr=0
        for data,original in zip(result["rows"],protocol["fixtures"],strict=True):
            tare,gross,n,w=original
            assert (data["tare"],data["gross"],data["reported"],data["optional_witness"])==tuple(original)
            obj=dict(artifact={"amount":n},witnesses={} if w is None else {"/amount":w},errors=[])
            # Only amount is numeric in the benchmark receipt.
            ok=Decimal(gross)-Decimal(tare)==Decimal(n)
            passed=allows(policy,obj)
            assert ok==data["correct"] and passed==data["passed"]
            fa+=not ok and passed
            fr+=ok and not passed
        assert (fa,fr)==(result["fa"],result["fr"])
    for file in (ROOT/"events").glob("*.json"):
        d=read(file)
        mass=list(csv.DictReader(io.StringIO(d["files"]["balance.csv"])))
        settings=json.loads(d["files"]["run.json"],parse_float=Decimal)
        v=(Decimal(mass[1]["grams"])-Decimal(mass[0]["grams"]))/1000/settings["density_kg_L"]
        assert Decimal(str(d["expected"]["amount"]))==v
        assert d["expected"]["decision"]==("release" if v<=settings["capacity_L"] else "hold")
        p=locked["candidate"] if file.stem.endswith("-child") else locked["deployed"] if file.stem.endswith("-deployed") else locked["parent"]
        assert policy_id(p)==d["policy"] and allows(p,d)==d["passed"]
        assert requests[file.stem]["system"]==p["task"]
    summary={"counts":dict(counts),"cumulative":110+counts["attempts"],"accepted":locked["accepted"],
             "reasons":locked["reasons"],"deployed":locked["version"],"blind_seal":read(OUT/"seal.json")}
    print(json.dumps(summary,indent=2))
    return summary


if __name__=="__main__":
    audit()
