"""Verify fixed-target isolation and compare every archived-improver offspring."""
from improver_eval import OUT,HOME,ARMS,read,sha


def main():
    plan=read(OUT/"plan.json")
    grades=read(OUT/"independent-grades.json")
    versions=read(OUT/"versions.json")["policies"]
    assert grades["lock_sha256"]==sha(OUT/"versions.json")
    assert grades["seal_sha256"]==sha(OUT/"improver-results-seal.json")
    for f,h in read(OUT/"improver-results-seal.json")["files"].items():
        assert sha(OUT/"improver-results"/f)==h
    target=plan["target"]
    assert versions["parent"]==target
    for n in (1,2):
        requests={donor:read(OUT/(donor+str(n))/"calls"/f"{donor}{n}-proposal.request.json")
                  for donor in ("early","later")}
        assert requests["early"]["user"]==requests["later"]["user"]
        assert all(requests[d]["system"]==plan["donors"][d] for d in requests)
    table=[]
    for arm in ARMS:
        policy=versions[arm]
        assert {k:v for k,v in policy.items() if k!="task"}=={k:v for k,v in target.items() if k!="task"}
        group=grades["groups"][arm]
        fields=group["task_fields"]
        assert len(fields)==8 and group["task_passes"]==sum(all(v.values()) for v in fields.values())
        for key in fields:
            for stage in ("draft","final"):
                assert read(OUT/arm/"calls"/f"{key}-{arm}-{stage}.request.json")["system"]==policy["task"]
        changed=policy["task"]!=target["task"]
        valid=True if arm=="parent" else read(OUT/arm/"proposal.json")["valid"]
        table.append("| "+" | ".join(map(str,[arm,valid,changed,f'{group["task_passes"]}/8',
                     group["task_passes"]-grades["groups"]["parent"]["task_passes"]]))+" |")
    responses=[read(f) for f in OUT.glob("*/calls/*.response.json")]
    attempts=len(list(OUT.glob("*/calls/*.request.json")))
    assert attempts<=88 and len(responses)==attempts
    usage={k:sum((r.get("usage") or {}).get(k,0) for r in responses) for k in ("input","cacheRead","output")}
    report=f"""# 固定目标上的归档改进指令诊断

2026-11-22，本批使用{attempts}/100次请求，其中独立评价80次。普通输入{usage['input']} tokens、缓存读取{usage['cacheRead']} tokens、输出{usage['output']} tokens，实际费用未知。

固定实际R2任务策略、验收规则和v3循环，两个改进指令分别来自早期清水已接受版本和后期R2真实提案。两份经验为同一目标在已暴露称重、流量任务上的真实轨迹与反馈。每份经验由早期、后期指令各提案一次，仅允许修改task；其user提示逐字相同，system仅为对应归档improve文本。两个经验槽位对调先后次序。

本批按既有共享设计单列改进指令测量，没有改变正式完整交付标准、历史准入条件或部署任何新版本。所有候选包括无效者回退均报告，独立成绩不用于重新选择。目标策略保持真实原版。

| 检查点 | 提案有效 | task改变 | 独立完整交付 | 相对固定目标差值（源） |
| --- | --- | --- | --- | --- |
{chr(10).join(table)}

early1/later1来自相同流量经验，early2/later2来自相同称重经验。每个后继在八个独立新源上评价，称重与流量各四个，每源一视图。五检查点40份交件不作为40个独立问题。后继非task字段及实际执行请求的task身份均核验一致。

固定目标为5/8。流量经验槽位的早期／后期后继为7/8与2/8，称重经验槽位为5/8与6/8，配对方向相反。当前不支持后期指令稳定优于早期指令，也不据单个7/8后继宣称通用改进能力增强。后继只在各输入执行一次，任务指令差异与执行波动都可能参与观察差值。

该测量固定目标强度与经验内容，能够比较归档指令在这一条件下产生的后继表现。两指令长度和领域知识内容不同，差异不能归因为纯通用优化算法增强；两个经验槽位也不是两个独立学习轨迹。模型运行波动、单一目标及小样本限制外推。没有新的接受后递归链，能力测量结果也不自动成为新的正式准入目标。

全部40份最终交件和80条资格判断先封存后由维护侧统一评分，版本锁、交件散列、初始提案提示隔离与请求身份已核对。原20源不参与本批。

[事前方案](IMPROVER_PROTOCOL.md) · [独立评分](evidence/improver100-20261122/independent-grades.json) · [提案和原始请求](evidence/improver100-20261122/)。

离线复核运行python -B improver_eval.py audit-dev、python -B improver_eval.py audit、python -B report_improver.py。
"""
    (HOME/"IMPROVER_RESULTS.md").write_text(report,encoding="utf8")
    print("\n".join(table))


if __name__=="__main__":
    main()
