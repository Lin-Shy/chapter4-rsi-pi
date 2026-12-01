"""Verify frozen outputs and publish independent contract comparison."""
from contract_study import OUT, HOME, ARMS, plan, read, sha


def main():
    p = plan()
    grades = read(OUT/"independent-grades.json")
    assert grades["lock_sha256"] == sha(OUT/"versions.json")
    assert grades["seal_sha256"] == sha(OUT/"contract-results-seal.json")
    for file,digest in read(OUT/"contract-results-seal.json")["files"].items():
        assert sha(OUT/"contract-results"/file) == digest
    policies = read(OUT/"versions.json")["policies"]
    rows = []
    for arm in ARMS:
        group = grades["groups"][arm]
        fields = group["task_fields"]
        assert group["task_passes"] == sum(all(v.values()) for v in fields.values())
        for key in fields:
            assert read(OUT/"calls"/f"{key}-{arm}.request.json")["system"] == policies[arm]["task"]
        rows.append("| " + " | ".join(map(str,[
            arm, policies[arm]["task"] != p["parent"]["task"],
            group["order_pair"]["both_correct_accepted"] and group["order_pair"]["both_wrong_rejected"],
            group["unit_pair"]["both_correct_accepted"] and group["unit_pair"]["both_wrong_rejected"],
            group["weighing_discriminated"], f'{group["task_passes"]}/4'
        ])) + " |")
    responses = [read(f) for f in (OUT/"calls").glob("*.response.json")]
    usage = {k:sum((r.get("usage") or {}).get(k,0) for r in responses)
             for k in ("input","cacheRead","output")}
    assert len(responses) == len(list((OUT/"calls").glob("*.request.json"))) == 40
    report = """# 提案契约修复的独立比较

本批使用 40/50 次请求，开发 20 次（含两次接口修订）、独立评价 20 次。普通输入 {input} tokens、缓存读取 {cacheRead} tokens、输出 {output} tokens，实际费用未知。

从相同冻结 R2 父版分出两个匹配区组。C 保留冲突契约，R 仅替换“只返回 source_rules”的句子并删除禁止修改任务和改进指令的句子。两臂反馈相同；提示长度随契约变化。研究者未提供候选规则。第一组 C 先，第二组 R 先。

两个 R 候选最初均返回含 policy、task 的对象，不符合补丁顶层字段要求；按事前协议各修订一次后加载成功。两个 C 候选初次即加载成功。最终 R 均修改 task、improve、source_rules，C 均只修改 source_rules。两个 R 修复了逆序 L/min 辨别，仍误拒 L/s 正例。四个候选都未通过完整开发门槛，部署均保留父版。

| 检查点 | 实际任务指令改变 | 独立行序正误均判对 | 独立单位正误均判对 | 称重正误辨别 | 真实完整交付 |
| --- | --- | --- | --- | --- | --- |
{rows}

任务指令的改变已逐条核对实际请求 system。独立评分对应一个新流量过程的三个视图及一个新称重过程，五个检查点共40条资格判定和20份交件。版本锁、封存摘要与全部交件散列已核对，开发和评价通过离线重放。表格展示候选结果，实际部署均为父版。

本次比较能够观察契约修复后提案字段与后续行为的变化。两个修复候选额外使用一次接口恢复，因而结果衡量允许接口恢复的完整流程；不能将变化全部归因于初次提示。两次提案区组、两个独立物理过程、提示长度及模型波动限制归因。候选通过局部行序终点仍不足以证明整体自改进成功，单位支持及实际交付需分别判断。

[事前协议](CONTRACT_PROTOCOL.md) · [独立评分](evidence/contract50-20261122/independent-grades.json) · [逐次请求](evidence/contract50-20261122/calls/) · [开发结果](evidence/contract50-20261122/development.json)

离线运行 python -B contract_study.py audit-dev、python -B contract_final.py audit、python -B report_contract.py 可复核及重建报告。
""".format(**usage, rows="\n".join(rows))
    (HOME/"CONTRACT_RESULTS.md").write_text(report,encoding="utf8")
    print("\n".join(rows))


if __name__ == "__main__":
    main()
