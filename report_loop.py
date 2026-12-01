"""Reconcile official final grades and post-hoc draft diagnostics."""
import json
from loop_study import OUT, HOME, ARMS, plan, read, sha, truth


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
    assert g["seal_sha256"]==sha(OUT/"loop-results-seal.json")
    for file,digest in read(OUT/"loop-results-seal.json")["files"].items():
        assert sha(OUT/"loop-results"/file)==digest
    tasks=read(OUT/"loop-public/tasks.json")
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

研究者把执行流程改为草稿、计算器解析、最终交件。第二步接收实际执行结果，不含参考答案，也不自动改写判断。该流程在两个开发轮次固定。每轮Pi自主提出task更新，仅在称重和流量共同门槛保持所有原正确字段并新增完整交付时接受。

两轮候选均可加载，但均未保持原正确字段，也没有新增完整交付，故均拒绝。第二轮沿用第一轮拒绝后的父版，最终三个检查点的策略对象完全相同。两轮执行与决定完整保存，未将单次交件修正计为版本承接。

## 独立结果

| 检查点 | 草稿完整交付 | 最终完整交付 | amount正确 | decision正确 | evidence正确 |
| --- | --- | --- | --- | --- | --- |
{rows}

single使用父版单阶段，fixed使用同父版两阶段，evolved使用两轮后的实际部署版两阶段。两轮没有接受更新，因此fixed与evolved为同策略同流程的独立运行，差异只能作为运行波动描述。single与fixed比较包含额外一次推理和计算结果回传的共同作用，无法单独归因于其中一项。

最终交付由题集侧独立评分。草稿完整交付为评分后对公开输入的研究侧复算，未用于选优；同一复算与全部12份最终独立评分逐项一致。独立材料包含两个物理过程、四个任务视图、八份资格件，三流量视图共享一个过程。样本量和单次运行限制外推。

两阶段检查点的8份最终响应均含说明文字，严格JSON解码返回空交件，故全部字段失败。第二阶段提示没有重复第一阶段的JSON输出契约，这是研究者执行接口缺陷。某些原始文字中存在数值和判断的修正，但不符合冻结交件格式，仍计失败。该结果不能据此排除正确实现的两阶段反馈效果。

版本锁、12份最终交件和24条资格判定封存摘要已核对。开发及独立评价均通过离线重放。模型任务指令在所有实际请求中与冻结版本一致。

[事前协议](LOOP_PROTOCOL.md) · [独立评分](evidence/loop50-20261122/independent-grades.json) · [逐轮事件](evidence/loop50-20261122/events/) · [逐次请求](evidence/loop50-20261122/calls/)

离线复核依次运行python -B loop_study.py audit-dev、python -B loop_study.py audit-eval及python -B report_loop.py。
""".format(**usage,rows="\n".join(table))
    diagnostic=OUT/"format-diagnostic-results.json"
    if diagnostic.exists():
        results=read(diagnostic)
        success=sum(correct(block["current"],result["final"]["resolved_artifact"])
                    for block,result in zip(plan()["rounds"],results))
        text+=f"""

## 单列的格式修复诊断

主批评分后追加4次请求，仅使用已暴露的两个当前开发任务。研究者在第二阶段重复JSON-only输出契约和原计算器说明，沿用原父版，未生成新策略。两份最终响应均可解析，完整交付{success}/2。该结果是开发输入上的研究者接口修复验证，未做独立新任务评价，不能计为Pi递归收益。

全批累计46/50次。追加4次普通输入1654 tokens、输出176 tokens、缓存0。主批42次及其独立分母保持单列。修复程序为loop_format_diagnostic.py，事前追加范围及原封存摘要见format-diagnostic-plan.json。
"""
    (HOME/"LOOP_RESULTS.md").write_text(text,encoding="utf8")
    (OUT/"execution-summary.json").write_text(json.dumps(diagnostics,indent=2),encoding="utf8")
    print("\n".join(table))


if __name__=="__main__":
    main()
