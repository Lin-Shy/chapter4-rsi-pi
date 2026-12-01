"""Offline replay and publication table for v1.0.0 development IDs 01 through 12."""
import csv
import json
from collections import Counter

from engineering_study import HOME, BASE, policy_id, read
from pack_dev_stage import ROOT, run

FAMILIES={"filter":"过滤器差压","sieve":"筛上质量","gauge":"仪表校验"}


def table(header,rows):
    def line(items):
        return "| "+" | ".join(map(str,items))+" |"
    return "\n".join([line(header),line(["---"]*len(header)),*(line(row) for row in rows)])


def cell(e):
    if e["raw"] is None:
        return "无有效交件"
    artifact=e["artifact"] if isinstance(e["artifact"],dict) else {}
    return f"{artifact.get('decision','缺失')} / {artifact.get('amount','缺失')} / "+("通过" if e["success"] else "失败")


def publish():
    run(offline=True)
    from pack_dev_missing import recover
    recover(offline=True)
    plan=read(ROOT/"protocol.json")
    calls=[]
    sessions=set()
    for f in sorted((ROOT/"calls").glob("*.request.json")):
        label=f.name.removesuffix(".request.json")
        q=read(f)
        r=read(f.with_name(label+".response.json"))
        assert r["session"] not in sessions and r["calls"]==1
        sessions.add(r["session"])
        assert [m["content"] for m in r["sent"]["messages"]]==[q["system"],q["user"]]
        assert not any(f"C4X{n}" in q["user"] for n in range(13,25))
        usage=r["usage"]
        calls.append(dict(label=label,session=r["session"],status=r["stop"],error=r.get("transportError"),
                    input=usage["input"],cache=usage["cacheRead"],output=usage["output"],ms=r["ms"]))
    assert len(calls)+plan["prior_attempts"]<=120
    with (ROOT/"attempts.csv").open("w",encoding="utf-8-sig",newline="") as file:
        w=csv.DictWriter(file,fieldnames=list(calls[0]))
        w.writeheader()
        w.writerows(calls)
    events={f.stem:read(f) for f in (ROOT/"events").glob("*.json") if "-decision" not in f.name}
    totals=Counter()
    rows=[]
    for task in plan["tasks"]:
        name=task["id"]
        items={k:e for k,e in events.items() if e["sample"]==name}
        grouped=[c for c in calls if name in c["label"]]
        n=len(grouped)
        root=items.pop("base-"+name)
        extra="；".join(("单列补测" if k.startswith("missing-") else "候选" if "-child-" in k else "现役父版")+" "+cell(e) for k,e in sorted(items.items())) or "—"
        rows.append([name,FAMILIES[task["family"]],n,sum(c["status"]!="error" for c in grouped),cell(root),extra])
        totals.update(baseline_success=int(root["success"]),baseline_valid=int(root["raw"] is not None))
    rounds=[]
    parent=BASE
    for i in range(1,4):
        r=read(ROOT/"events"/f"round{i}-decision.json")
        assert r["parent"]==policy_id(parent)
        p=r["candidate"]
        delta=(", ".join(k for k in BASE if p.get(k)!=parent[k]) or "无") if isinstance(p,dict) and set(p)==set(BASE) else "无可部署变更"
        counts=" / ".join(f'{sum(pair[arm]["success"] for pair in r["paired"])}/{len(r["paired"])}' for arm in ("parent","child")) if r["paired"] else "未配对"
        diagnostics=r["final_diagnostic"] or "有效"
        if r["initial_diagnostic"] and r["initial_diagnostic"]!=r["final_diagnostic"]:
            diagnostics=r["initial_diagnostic"]+" → "+diagnostics
        reason={"regression":"退化，拒绝","gain with retention":"改善且保持，接受","no qualifying gain":"无合格改善，拒绝",
                "unchanged policy":"同版本，保留父版","abstained":"主动弃权"}.get(r["reason"],r["reason"])
        rounds.append([i,sum(c["label"].startswith(f"round{i}-proposal") for c in calls),delta,diagnostics,counts,
                      f'{r["before"]} → {r["after"]}' if r["after"] is not None else "未验证",reason])
        if r["accepted"]:
            parent=p
            totals["accepted"]+=1
    assert read(ROOT/"deployment.json")["id"]==policy_id(parent)
    successes=sum(c["status"]!="error" for c in calls)
    task_requests=sum(r[2] for r in rows)
    assert task_requests+sum(r[1] for r in rounds)==len(calls)
    text=["# v1.0.0 开发分区第二阶段结果",
          f"十二个开发实例此前均无 Pi 调用。固定基线产生 {totals['baseline_valid']}/12 份可解析交件，完整通过 {totals['baseline_success']}/12。三个任务族依次提供三轮自改进机会，共接受 {totals['accepted']} 次，最终部署版本为 `{policy_id(parent)[:12]}`。这些题参与开发和接受决策，不能用于声称盲测收益。",
          "## 研究者修复与独立验证",
          "上阶段的清水开发题要求判定放行状态，却没有明确列出小写枚举。新入口显式告知 decision 对大小写敏感；v1.0.0 公开题本身已列出 release/hold。以 C4X01 的同一数值 7 和两份相同文件名进行无模型差分测试：release 三字段全过，换成 RELEASE 仅 decision 失败。宿主保留模型原文，未在评分前改写大小写。历史清水运行仍按冻结契约重放。",
          "提案会话使用现役改进指令，输入只说明策略对象接口，单独标识任务数据。加载器记录传输、解析、键结构、检查名和指令长度错误。原始提案和修订调用均计入预算。接口与大小写修复归入平台版本，不计为 Pi 提案。",
          "## 每题真实调用与官方判分",
          "交件单元格依次列出 decision、amount、独立 grade 的完整判分。请求数含失败及重试。现役父版仍是根版本时，配对验证复用同批、同题、同版本的已封存基线交件，因此没有重复计一次父版调用。",
          table(["开发题","任务族","任务请求数","有模型响应","固定基线","其他实际交件"],rows),
          "C4X01 首次和一次原样重试均连接超时。三轮决策封存后，单独协议仅对这道缺件题重发一次完全相同的请求，得到 release / 7，官方三字段全过。补测只用于补齐工程交件，不回填正式 9/12。原基线剩余两项失败 C4X03、C4X09 均为判定错误，数值和文件引用正确。",
          "## 逐轮提案",
          table(["轮","提案请求数","变化字段","接口诊断","父 / 子完整通过","资格 [误收,误拒]","决定"],rounds),
          "首轮候选只修改验收检查，在两道配对题上与父版同为 1/2。资格误收从 3/4 降到 1/4，正确件误拒从 0/3 增到 1/3，触发退化拒绝。第二轮提案与现役策略相同。第三轮 Pi 主动弃权，理由是现有水箱指令与仪表校验任务有差异，开发反馈不足以支持它确信可复用的修改。筛分四题共用同一原始记录表，并非四份独立测量。",
          "## 预算与复核",
          f"本批 {len(calls)} 次尝试，包括 {task_requests} 次任务调用和 {len(calls)-task_requests} 次提案调用；{successes} 次有响应，{len(calls)-successes} 次传输失败。上批 91 次，累计 {91+len(calls)}/120，余 {29-len(calls)} 次。服务报告非缓存输入 {sum(c['input'] for c in calls):,} tokens、缓存读取 {sum(c['cache'] for c in calls):,} tokens、输出 {sum(c['output'] for c in calls):,} tokens，逐次历时合计 {sum(c['ms'] for c in calls)/1000:.2f} 秒；未提供实际账单。",
          f"其中正式开发占 18 次，单列缺件补测占 1 次。离线重放核对了 {len(sessions)} 个独立会话和 {len(events)} 条提交记录（含一次空交件），重新调用绑定散列的官方 grade，核对每轮部署决定。C4X13–24 未进入本批请求、提案反馈或选优。[冻结协议](PACK_DEV_PROTOCOL.md) · [补测协议](evidence/pack-dev-stage2/missing-protocol.json) · [逐次调用 CSV](evidence/pack-dev-stage2/attempts.csv) · [交件和原始判分](evidence/pack-dev-stage2/events/)"]
    (HOME/"PACK_DEV_RESULTS.md").write_text("\n\n".join(text)+"\n",encoding="utf8")


if __name__=="__main__":
    publish()
