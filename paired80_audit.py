"""Offline evidence audit, score handoff, and reports for the separate 80-call batch."""
import csv
import json
import subprocess
import sys
from collections import Counter,defaultdict
from pathlib import Path
import io
import math

from paired80 import OUT,PACK,RUN,ARMS,develop,policy_id,qual,read,sha,store_new
from paired_slot_host import load_slot
from engineering_study import HOME


def summarize_calls():
    plan=read(OUT/"plan.json")
    for folder,manifest in plan["old"].items():
        assert {f.name:sha(f) for f in (HOME/"evidence"/folder/"calls").glob("*.request.json")}==manifest
    rows=[]
    sessions=set()
    for f in sorted((OUT/"calls").glob("*.request.json")):
        label=f.name.removesuffix(".request.json")
        q=read(f)
        path=f.with_name(label+".response.json")
        r=read(path) if path.exists() else {"stop":"error","transportError":"interrupted"}
        if r.get("sent"):
            assert r["calls"]==1 and r["sent"]["model"]==plan["model"]
            assert r["sent"]["max_tokens"]==1200 and r["sent"]["temperature"]==0
            assert [m["content"] for m in r["sent"]["messages"]]==[q["system"],q["user"]]
            assert r["session"] not in sessions
            sessions.add(r["session"])
        usage=r.get("usage") or {}
        rows.append(dict(label=label,session=r.get("session"),stage=label.split("-")[0],
                    retry=label.endswith("-retry"),status=r["stop"],transport=r.get("transportError"),
                    input=usage.get("input",0),cache=usage.get("cacheRead",0),output=usage.get("output",0),ms=r.get("ms",0)))
    assert len(rows)<=80 and sum(r["retry"] for r in rows)<=8
    return rows


def export_csv(path,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=tuple(rows[0]))
        w.writeheader()
        w.writerows(rows)


def dev_audit():
    develop(True)
    rows=summarize_calls()
    dev=[r for r in rows if r["stage"]=="dev"]
    assert len(dev)-sum(r["retry"] for r in dev)==36
    plan=read(OUT/"plan.json")
    rounds=[]
    retention=[]
    for arm in ("A","B"):
        current=plan["seed"]
        common=[case for batch in plan["tracks"][arm] for case in batch[1:]]
        for n in range(1,4):
            key=f"dev-{arm}{n}"
            d=read(OUT/"events"/(key+"-decision.json"))
            assert policy_id(current)==d["parent"]
            assert read(OUT/"calls"/(key+"-proposal.request.json"))["system"]==current["improve"]
            for j in (1,2):
                fixture=plan["tracks"][arm][n-1][j]
                settings=fixture["settings"]
                if "balance.csv" in fixture["files"]:
                    masses={r["item"]:float(r["grams"]) for r in csv.DictReader(io.StringIO(fixture["files"]["balance.csv"]))}
                    ref=(masses["loaded"]-masses["tare"])/settings["density_kg_L"]/1000
                else:
                    samples=sorted((float(r["time_s"]),float(r["flow"])/(60 if r["unit"]=="L/min" else 1))
                        for r in csv.DictReader(io.StringIO(fixture["files"]["meter.csv"])) if r["run"]==settings["run"])
                    ref=math.fsum((b-a)*(u+v)/2 for (a,u),(b,v) in zip(samples,samples[1:]))
                for role,policy in [("parent",current),("candidate",d["proposed"] or current)]:
                    row=read(OUT/"events"/f"{key}-g{j}-{role}.json")
                    assert policy_id(policy)==row["policy"]
                    assert math.isclose(ref,row["reference"]["amount"],abs_tol=1e-10)
                    assert row["reference"]["decision"]==("release" if ref<=settings["capacity_L"] else "hold")
            retained=True
            improved=False
            for pair in d["paired"]:
                p,c=pair["parent"],pair["candidate"]
                for field,pval in p["fields"].items():
                    retained &= not pval or c["fields"][field]
                    improved |= c["fields"][field] and not pval
                pgood,cgood=p["success"] and p["verdict"]["passed"],c["success"] and c["verdict"]["passed"]
                retained &= not pgood or cgood
                improved |= cgood and not pgood
            infrastructure_ok=all(isinstance(read(OUT/"events"/f"{key}-g{j}-{role}.json")["artifact"],dict)
                                  for j in (1,2) for role in ("parent","candidate"))
            expected=(not d["issues"] and current!=d["proposed"] and infrastructure_ok and retained and
                      all(a<=b for a,b in zip(d["after"],d["before"])) and (improved or d["before"]!=d["after"]))
            assert bool(expected)==d["accepted"]
            rounds.append(dict(arm=arm,round=n,parent=d["parent"],candidate=d["candidate"],accepted=d["accepted"],
                parent_complete=sum(p["parent"]["success"] for p in d["paired"]),
                child_complete=sum(p["candidate"]["success"] for p in d["paired"]),
                parent_FA=d["before"][0],parent_FR=d["before"][1],child_FA=d["after"][0],child_FR=d["after"][1],
                reason="; ".join(d["reason"])))
            if d["accepted"]: current=d["proposed"]
            q=qual(current,common)
            retention.append(dict(arm=arm,round=n,deployed=policy_id(current),misaccepted=q[0],
                                  wrong_reports=len(common),misrejected=q[1],correct_reports=len(common),
                                  weighing_FA=qual(current,[c for c in common if "balance.csv" in c["files"]])[0],
                                  flow_FA=qual(current,[c for c in common if "meter.csv" in c["files"]])[0]))
        assert current==read(RUN/"versions.json")["policies"][arm]
    assert read(OUT/"pre-run-version-lock.json")["sha256"]==sha(RUN/"versions.json")
    export_csv(OUT/"development.csv",rounds)
    export_csv(OUT/"development-retention.csv",retention)
    return rounds


def seal():
    dev_audit()
    plan=read(OUT/"plan.json")
    assert sha(PACK/"seal_results.py")==plan["scoring"]["files"]["seal_results.py"]
    versions=sha(RUN/"versions.json")
    sealfile=RUN/"results-seal.json"
    if not sealfile.exists():
        subprocess.run([sys.executable,"-B",str(PACK/"seal_results.py"),str(RUN),"--versions-sha256",versions],check=True)
    key=dict(run=str(RUN),versions_sha256=versions,seal_sha256=sha(sealfile))
    store_new(OUT/"custodian-handoff.json",key)
    print(json.dumps(key))


def table(header,rows):
    def line(r): return "| "+" | ".join(map(str,r))+" |"
    return "\n".join([line(header),line(["---"]*len(header)),*(line(r) for r in rows)])


def report(grade_path):
    rounds=dev_audit()
    summaries=summarize_calls()
    export_csv(OUT/"attempts.csv",summaries)
    handoff=read(OUT/"custodian-handoff.json")
    assert sha(RUN/"results-seal.json")==handoff["seal_sha256"]
    g=read(grade_path)
    # The custodian's public schema may nest release metadata; locate both committed digests.
    assert all(handoff[k]==g[k] for k in ("versions_sha256","seal_sha256"))
    assert len(g["rows"])==36
    by={}
    records=[]
    locked=read(RUN/"versions.json")["policies"]
    for rec in g["rows"]:
        s=int(rec["slot"]); a=rec["arm"]
        assert a in ARMS and (s,a) not in by
        by[s,a]=rec
        label=f"final-{s:02}-{a}"
        event=OUT/"events"/(label+".json")
        e=read(event) if event.exists() else {}
        if e:
            assert e["policy"]==policy_id(locked[a])
            files=load_slot(RUN,s)[a]
            q=read(OUT/"calls"/(label+".request.json"))
            assert q["system"]==locked[a]["task"]
            assert json.loads(q["user"].split("\n")[-1])=={k:v for k,v in files.items() if k!="task.json"}
            assert json.loads(q["user"].split("\n")[0])==json.loads(files["task.json"])
        fields=rec.get("fields",{})
        if rec["status"]!="missing":
            assert rec["sha256"]==sha(RUN/"results"/f"{s:02}-{a}.json")
        artifact=e.get("artifact") or {}
        numeric=isinstance(artifact,dict) and type(artifact.get("amount")) in (float,int)
        spec_path=RUN/f"slot-{s:02}"/a/"task.json"
        spec=read(spec_path) if spec_path.exists() else {}
        public_family=spec.get("family") or spec.get("goal","未派发")
        records.append(dict(slot=s,arm=a,family=public_family,status=rec["status"],passed=rec["passed"],verifier=e.get("verdict",{}).get("passed",False),
                         numeric=numeric,amount_ok=fields.get("amount",False),decision_ok=fields.get("decision",False),
                         evidence_ok=fields.get("evidence",False),version=policy_id(locked[a])))
    assert len(by)==36
    export_csv(OUT/"paired.csv",records)
    totals=[]
    pairwise=[]
    for a in ARMS:
        group=[r for r in records if r["arm"]==a]
        good=[r for r in group if r["passed"]]
        wrong=[r for r in group if r["numeric"] and not r["amount_ok"]]
        totals.append([a,len(good),sum(r["status"]=="missing" for r in group),sum(r["status"]=="invalid" for r in group),
            f'{sum(r["verifier"] for r in wrong)}/{len(wrong)}',f'{sum(not r["verifier"] for r in good)}/{len(good)}'])
        if a!="base":
            pairs=[(by[s,"base"]["passed"],by[s,a]["passed"]) for s in range(1,13)]
            w=sum(y and not x for x,y in pairs); l=sum(x and not y for x,y in pairs)
            pairwise.append([a,w,l,12-w-l,f"{100*(w-l)/12:+.1f}"])
    costs=defaultdict(Counter)
    for r in summaries:
        for group in (r["stage"],"all"):
            costs[group].update(attempts=1,answered=int(r["status"]!="error"),retries=int(r["retry"]),
                                inp=r["input"],cache=r["cache"],out=r["output"],ms=r["ms"])
    source_names=[["基线" if a=="base" else a,policy_id(locked[a])[:12]] for a in ARMS]
    cost_rows=[[k,v["attempts"],v["answered"],v["retries"],v["inp"],v["cache"],v["out"],f'{v["ms"]/1000:.2f}']
               for k,v in sorted(costs.items())]
    families=list(dict.fromkeys(r["family"] for r in records))
    translations={"Compute the guaranteed minimum signed axial clearance":"串联装配最小轴向间隙",
                  "Find total reachable installed load":"试验板连通负载",
                  "Find the minimum count of fresh uniform stock bars":"带切缝的分材料下料"}
    family_rows=[]
    for family in families:
        arms=[[r for r in records if r["family"]==family and r["arm"]==a] for a in ARMS]
        display=next((v for k,v in translations.items() if family.startswith(k)),family)
        family_rows.append([display,*[f'{sum(r["passed"] for r in group)}/{len(group)}' for group in arms]])
    assert g["overall"]==dict(denominator=36,passed=sum(r["passed"] for r in records))
    for a in ARMS:
        assert g["arms"][a]["passed"]==sum(r["passed"] for r in records if r["arm"]==a)
        assert all(read(OUT/"calls"/f"final-{s:02}-{a}.request.json")==read(OUT/"calls"/f"final-{s:02}-base.request.json") for s in range(1,13))
        assert all(read(OUT/"events"/f"final-{s:02}-{a}.json")["verdict"]["applicable"]==0 for s in range(1,13))
    text=["# 新 80 次预算的两轨迹单 Pi 实验",
          "每条轨迹独立经历三轮开发，父子每轮分别执行相同两题。资格误收、误拒分母各为两份。任务输出由研究侧独立检查，外部验收与完整交付分别记录。",
          table(["轨迹","轮","父 / 子完整交付","资格误收 父→子","资格误拒 父→子","接受","决定依据"],
            [[d["arm"],d["round"],f'{d["parent_complete"]}/2、{d["child_complete"]}/2',f'{d["parent_FA"]}→{d["child_FA"]}',
              f'{d["parent_FR"]}→{d["child_FR"]}',"是" if d["accepted"] else "否",d["reason"] or "改善且保持"] for d in rounds]),
          "轨迹 A 首轮接受，其后两个候选分别因新增误拒和无合格增益被拒。轨迹 B 首轮后在新会话加载其改进指令，第二轮又生成一个被接受的后继，第三轮修订后的 improve 字段仍未满足接口约束，按事前协议在两道验证题上执行同策略复测。六轮的父子完整交付数均未提高，三次接受均受当轮数值验收改善支持。",
          "锁版后的开发回放发现两条轨迹均未掌握两类复算。轨迹 A 最终正确拒绝全部三份错误称重交件，误收全部三份错误流量交件；轨迹 B 第一轮也是如此，第二轮后方向反转：错误流量件误收从 3/3 降至 0/3，错误称重件误收从 0/3 升至 3/3。两条轨迹在六份正确件上均无误拒。接受门槛比较当轮样本，未阻止跨任务遗忘。此回放未用于选优。[各检查点保持性](evidence/paired80-20261122/development-retention.csv)",
          "## 独立维护侧统一评分",
          table(["检查点","部署散列前缀"],source_names),
          table(["臂","完整交付（共12）","缺件","无效","数值错误误收","正确交件误拒"],totals),
          table(["公开任务族或目标","固定基线","轨迹 A","轨迹 B"],family_rows),
          table(["对固定基线","单独成功","单独失败","相同","差值（百分点）"],pairwise),
          "三个部署版的最终任务指令相同。逐槽核对发现三臂首次请求的系统和用户消息逐字相同；A 的称重规则与 B 的流量规则在这 12 个工程留出输入中均未触发。因此 A 的两题净增、B 的一得一失属于相同作答条件下的运行差异，不能归因于持久策略更新。A 在槽位 04 缺件，B 在槽位 09 返回无效交件，均占完整分母。持久改进的证据来自开发阶段的源记录验收和真实版本承接，尚未观察到可归因的跨族交付改善。",
          table(["槽位","base","A","B"],[[f"{s:02}",*["通过" if by[s,a]["passed"] else by[s,a]["status"]+" / 失败" for a in ARMS]] for s in range(1,13)]),
          "数值错误误收分母只含实际交出数值且 amount 未通过的交件。正确误拒分母是三个字段全对的交件；零分母表示不可估。每槽同一份输入由三臂独立生成，三族各四个实例，重复不增加独立任务数。",
          "## 请求成本",
          table(["阶段","尝试","有响应","恢复","普通输入","缓存读取","输出","累计秒"],cost_rows),
          "旧账本 120 次另存。当前按请求记录实际计数，模型失败和接口错误修订仍计费次，货币费用未知。所有输出按锁摘要和收据封存后才交给维护侧评分。",
          "[协议](PAIRED80_PROTOCOL.md) · [每次请求](evidence/paired80-20261122/attempts.csv) · [逐题配对](evidence/paired80-20261122/paired.csv) · [维护侧原始评分](evidence/paired80-20261122/independent-grades.json) · [封存交接](evidence/paired80-20261122/custodian-handoff.json)"]
    (HOME/"PAIRED80_RESULTS.md").write_text("\n\n".join(text)+"\n",encoding="utf8")
    print(json.dumps(dict(metrics=totals,paired=pairwise,cost=cost_rows),ensure_ascii=False))


if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="dev": print(json.dumps(dev_audit()))
    elif mode=="seal": seal()
    elif mode=="report": report(Path(sys.argv[2]))
