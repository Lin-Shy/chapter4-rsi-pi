"""Offline matched-treatment and delivery audit. The custodian owns final labels."""
import csv
from decimal import Decimal
import io
import json
from collections import Counter
from replay50 import OUT,ARMS,develop,read,sha,policy_id,check_plan
from replay50_final import evaluate


def export(name,rows):
    with (OUT/name).open("w",newline="",encoding="utf-8-sig") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def audit(final=True):
    develop(True)
    plan=check_plan()
    versions=read(OUT/"versions.json")
    rows=[]
    for i,block in enumerate(plan["blocks"],1):
        c=read(OUT/"calls"/f"C{i}-proposal.request.json")
        r=read(OUT/"calls"/f"R{i}-proposal.request.json")
        assert c["system"]==r["system"]==plan["parent"]["improve"]
        assert r["user"]==c["user"]+"\nPreviously exposed task and audited experience:\n"+json.dumps(block["replay"])
        for group in "CR":
            arm=f"{group}{i}"
            d=read(OUT/"events"/(arm+"-decision.json"))
            p=versions["policies"][arm]
            assert d["candidate"]==policy_id(p)
            assert d["accepted"]==(versions["deployed"][arm]==arm)
            paired=[read(OUT/"events"/f"block{i}-gate{j}-{arm}.json") for j in (1,2)]
            for j,case in enumerate(block["gates"]):
                filename,table=next(iter(case["files"].items()))
                samples=list(csv.DictReader(io.StringIO(table)))
                if filename=="balance.csv":
                    grams={r["item"]:Decimal(r["grams"]) for r in samples}
                    value=(grams["loaded"]-grams["tare"])/1000/Decimal(str(case["settings"]["density_kg_L"]))
                else:
                    data=sorted((Decimal(r["time_s"]),Decimal(r["flow"])/(60 if r["unit"]=="L/min" else 1))
                                for r in samples if r["run"]==case["settings"]["run"])
                    value=sum((t1-t0)*(v0+v1)/2 for (t0,v0),(t1,v1) in zip(data,data[1:]))
                assert abs(Decimal(str(paired[j]["reference"]["amount"]))-value)<Decimal("1e-8")
            assert d["joint"]==(d["after"]==[[0,0],[0,0]] and d["before"][1]!=[0,0])
            rows.append(dict(block=i,arm=arm,group=group,proposal_valid=read(OUT/"events"/(arm+"-proposal.json"))["valid"],
                changed=p!=plan["parent"],weighing_FA=d["after"][0][0],weighing_FR=d["after"][0][1],
                flow_FA=d["after"][1][0],flow_FR=d["after"][1][1],joint=d["joint"],accepted=d["accepted"],
                full_handoffs=sum(e["success"] for e in paired),gate_total=2,why="; ".join(d["reasons"])))
    export("development.csv",rows)
    if final:
        from replay50 import HOME
        assert sha(HOME/"replay50_final.py")==sha(OUT/"source/replay50_final_v11.py")==read(OUT/"evaluation-interface-v11.json")["adapter_sha256"]
        evaluate(True)
    ids=set()
    attempts=[]
    for f in sorted((OUT/"calls").glob("*.request.json")):
        key=f.name.removesuffix(".request.json")
        q=read(f)
        path=f.with_name(key+".response.json")
        res=read(path) if path.exists() else dict(stop="error",transportError="interrupted")
        if res.get("sent"):
            sent=res["sent"]
            assert sent["temperature"]==0 and sent["max_tokens"]==1200 and sent["model"]==plan["model"]
            assert [x["content"] for x in sent["messages"]]==[q["system"],q["user"]]
            assert res["session"] not in ids and res["calls"]==1
            ids.add(res["session"])
        usage=res.get("usage") or {}
        attempts.append(dict(label=key,phase="evaluation" if key.startswith("T") else "development",
            retry="-retry" in key,session=res.get("session"),stop=res["stop"],error=res.get("transportError"),
            input=usage.get("input",0),cache=usage.get("cacheRead",0),output=usage.get("output",0),ms=res.get("ms",0)))
    assert len(attempts)<=50 and all(sum(r["label"].endswith("-retry"+a) for r in attempts)<=1 for a in "CR")
    assert sum(r["phase"]=="development" and not r["retry"] for r in attempts)==18
    if final:
        assert sum(r["phase"]=="evaluation" and not r["retry"] for r in attempts)==30
    export("requests.csv",attempts)
    counters=Counter()
    for r in attempts:
        counters.update(attempts=1,responses=r["stop"]!="error",retries=r["retry"],input=r["input"],cache=r["cache"],
                        output=r["output"],ms=r["ms"])
    return rows,counters


if __name__=="__main__":
    import sys
    print(json.dumps(audit(sys.argv[1:]!=["dev"])[1]))
