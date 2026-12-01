"""Reconcile official final grades and post-hoc draft diagnostics."""
import json
from loopfix_study import OUT, HOME, ARMS, plan, read, sha, truth


def correct(case, artifact):
    if not isinstance(artifact,dict):
        return False
    amount=float(truth(case))
    return (type(artifact.get("amount")) in (int,float)
            and abs(artifact["amount"]-amount)<=1e-8
            and artifact.get("decision")==("release" if amount<=case["settings"]["capacity_L"] else "hold")
            and sorted(artifact.get("evidence",[]))==sorted(case["files"]))


def main():
    plan()
    g=read(OUT/"independent-grades.json")
    assert g["lock_sha256"]==sha(OUT/"versions.json")
    assert g["seal_sha256"]==sha(OUT/"loopfix-results-seal.json")
    for file,digest in read(OUT/"loopfix-results-seal.json")["files"].items():
        assert sha(OUT/"loopfix-results"/file)==digest
    tasks=read(OUT/"loopfix-public/tasks.json")
    versions=read(OUT/"versions.json")["policies"]
    assert versions["single"]==versions["fixed"]==versions["evolved"]
    table=[]
    diagnostics={}
    for arm in ARMS:
        group=g["groups"][arm]
        draft=0
        for key,case in tasks.items():
            event=read(OUT/"events"/(key+"-"+arm+".json"))
            assert correct(case,event["artifact"])==all(group["task_fields"][key].values())
            if arm!="single":
                draft+=correct(case,event["trace"]["draft"]["resolved_artifact"])
            for suffix in (["single"] if arm=="single" else ["draft","final"]):
                request=read(OUT/"calls"/f"{key}-{arm}-{suffix}.request.json")
                assert request["system"]==versions[arm]["task"]
        diagnostics[arm]=dict(draft_complete=None if arm=="single" else draft,final_complete=group["task_passes"])
        fields=group["task_fields"]
        table.append("| "+" | ".join(map(str,[arm,"—" if arm=="single" else f"{draft}/4",
            f'{group["task_passes"]}/4',*[f'{sum(v[k] for v in fields.values())}/4' for k in ("amount","decision","evidence")]]))+" |")
    decisions=[read(OUT/"events"/f"round{n}-decision.json") for n in (1,2)]
    assert not any(d["accepted"] for d in decisions)
    responses=[read(f) for f in (OUT/"calls").glob("*.response.json") if not f.name.startswith("format-")]
    assert len(responses)==len([f for f in (OUT/"calls").glob("*.request.json") if not f.name.startswith("format-")])==42
    usage={k:sum((r.get("usage") or {}).get(k,0) for r in responses) for k in ("input","cacheRead","output")}
    text="""# 固定两阶段循环与两轮策略承接

2026-11-22，使用42/50次请求，开发22次，独立评价20次，42份响应全部保存，未触发提案恢复。普通输入{input} tokens、缓存读取{cacheRead} tokens、输出{output} tokens，实际费用未知。

研究者固定草稿、计算器解析、最终交件的两阶段流程，并在第二阶段重申完整JSON输出契约。第二步接收实际执行结果，不含参考答案，也不自动改写判断。该流程在两个开发轮次固定。每轮Pi自主提出task更新，仅在称重和流量共同门槛保持所有原正确字段并新增完整交付时接受。

两轮候选均可加载，均保持原正确字段，但没有新增完整交付，故均拒绝。第二轮沿用第一轮拒绝后的父版，最终三个检查点的策略对象完全相同。两轮执行与决定完整保存，未将单次交件修正计为版本承接。

## 独立结果

| 检查点 | 草稿完整交付 | 最终完整交付 | amount正确 | decision正确 | evidence正确 |
| --- | --- | --- | --- | --- | --- |
{rows}

single使用父版单阶段，fixed使用同父版两阶段，evolved使用两轮后的实际部署版两阶段。两轮没有接受更新，因此fixed与evolved为同策略同流程的独立运行，差异只能作为运行波动描述。single与fixed比较包含额外一次推理和计算结果回传的共同作用，无法单独归因于其中一项。

最终交付由题集侧独立评分。草稿完整交付为评分后对公开输入的研究侧复算，未用于选优；同一复算与全部12份最终独立评分逐项一致。独立材料包含两个物理过程、四个任务视图、八份资格件，三流量视图共享一个过程。样本量和单次运行限制外推。

12份最终响应均解析为JSON对象，前批第二阶段整份解析失败的缺陷在本批独立输入上未复现。不过fixed的T04将evidence写成对象而非文件名列表，该字段仍计失败。其余数值、决策错误按原规则计入，格式修复不代表任务正确。

fixed完整交付仍为1/4，与single相同；evolved为2/4，但其策略与fixed完全相同，不能将这一差值归为自改进。两阶段的水量字段均为3/4，单阶段为1/4；这一小样本观察同时包含额外推理与结果回传的作用。两轮均未接受新版本，当前没有递归承接收益证据。



版本锁、12份最终交件和24条资格判定封存摘要已核对。开发及独立评价均通过离线重放。模型任务指令在所有实际请求中与冻结版本一致。

[事前协议](LOOPFIX_PROTOCOL.md) · [独立评分](evidence/loopfix50-20261122/independent-grades.json) · [逐轮事件](evidence/loopfix50-20261122/events/) · [逐次请求](evidence/loopfix50-20261122/calls/)

离线复核依次运行python -B loopfix_study.py audit-dev、python -B loopfix_study.py audit-eval及python -B report_loopfix.py。
""".format(**usage,rows="\n".join(table))
    (HOME/"LOOPFIX_RESULTS.md").write_text(text,encoding="utf8")
    (OUT/"execution-summary.json").write_text(json.dumps(diagnostics,indent=2),encoding="utf8")
    print("\n".join(table))


if __name__=="__main__":
    main()
