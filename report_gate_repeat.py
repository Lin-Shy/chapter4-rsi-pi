"""Verify independent field scores and reconstruct all five unchanged gate decisions."""
from gate_repeat import OUT,read,sha,HOME


def main():
    grades=read(OUT/"independent-grades.json")
    assert grades["seal_sha256"]==sha(OUT/"results-seal.json")
    for f,h in read(OUT/"results-seal.json")["files"].items():
        assert sha(OUT/"results"/f)==h
    assert len(grades["rows"])==20 and grades["repetition_denominator"]==5
    table=[]
    for repeat in range(1,6):
        rows={(r["task"],r["arm"]):r["fields"] for r in grades["rows"] if r["repeat"]==repeat}
        assert len(rows)==4
        retained=all(not value or rows[(task,"candidate")][field]
                     for task in ("G1","G2") for field,value in rows[(task,"parent")].items())
        before=sum(all(rows[(task,"parent")].values()) for task in ("G1","G2"))
        after=sum(all(rows[(task,"candidate")].values()) for task in ("G1","G2"))
        accepted=retained and after>before
        official=next(r for r in grades["summary"] if r["repeat"]==repeat)
        assert (retained,before,after,accepted)==(official["retained"],official["parent_complete"],
                                                official["candidate_complete"],official["accepted"])
        table.append(f"| {repeat} | {before}/2 | {after}/2 | {'接受' if accepted else '不接受'} |")
    responses=[read(f) for f in (OUT/"calls").glob("*.response.json")]
    assert len(responses)==len(list((OUT/"calls").glob("*.request.json")))==40
    usage={k:sum((r.get("usage") or {}).get(k,0) for r in responses) for k in ("input","cacheRead","output")}
    text=f"""# 固定目标下的五组开发准入复测

2026-11-22，使用40/50次请求，40份响应全部保存。普通输入{usage['input']} tokens、缓存读取{usage['cacheRead']} tokens、输出{usage['output']} tokens，实际费用未知。新增模型提案及持久更新均为零。

固定consistent50第一轮历史接受的父子、原两开发门槛及v3执行循环，五组全量重复。第一阶段提示与原请求逐字一致，最终提示随草稿变化。原始接受观察为父版1/2、候选2/2，单列为历史结果，不并入本次五组分母。

| 复测组 | 父版完整 | 候选完整 | 原准入规则重建 |
| --- | --- | --- | --- |
{chr(10).join(table)}

五组均为父子2/2，字段全部正确。保持条件均满足，但父版当组已饱和，严格新增完整交付不成立，因此复测接受0/5。父子分别合计10/10个任务次完整交付，独立物理源仍只有两个。该结果说明历史一次严格增益没有在本次五组观察中复现；不能将0/5解释为稳定误收率、后继失效概率或总体任务收益为零。

本批针对一个已接受目标事后提出复测，存在目标选择条件；服务权重未知，时间和请求顺序也限制对波动来源的解释。开发参考和准入规则没有改变，父版没有削弱，未以复测撤销历史接受或回写版本链。旧20源没有参与本批。

现有证据支持区分字段正确性与严格增益接受。相同目标的门槛可因父版观察结果改变而从可接受转为饱和，这不足以判定候选在任务分布上的价值。继续重复同目标对一般接受可靠性的信息有限，后续设计仍需预先确定开发分布、重复预算及独立评价，保持实际承接身份链。

20份交件封存后由维护侧独立复算并重建五组判定，研究侧重建结果一致。所有封存散列及离线重放通过。[事前方案](GATE_REPEAT_PROTOCOL.md) · [独立评分](evidence/gate-repeat50-20261122/independent-grades.json) · [独立复核](evidence/gate-repeat50-20261122/INDEPENDENT_REVIEW.md)

离线复核运行python -B gate_repeat.py audit及python -B report_gate_repeat.py。
"""
    (HOME/"GATE_REPEAT_RESULTS.md").write_text(text,encoding="utf8")
    print("\n".join(table))


if __name__=="__main__":
    main()
