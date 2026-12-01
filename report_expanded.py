"""Pair final independent scores by physical source and verify the frozen comparison."""
import csv
from expanded_eval import OUT,HOME,ARMS,read,sha


def main():
    grades=read(OUT/"independent-grades.json")
    assert grades["lock_sha256"]==sha(OUT/"versions.json")
    assert grades["seal_sha256"]==sha(OUT/"expanded-results-seal.json")
    for name,digest in read(OUT/"expanded-results-seal.json")["files"].items():
        assert sha(OUT/"expanded-results"/name)==digest
    tasks=read(OUT/"expanded-public/tasks.json")
    assert len(tasks)==20
    versions=read(OUT/"versions.json")["policies"]
    assert versions["fixed"]["task"]!=versions["evolved"]["task"]
    rows=[]
    for key,case in sorted(tasks.items()):
        family="mass" if "balance.csv" in case["files"] else "flow"
        row=dict(id=key,family=family)
        for arm in ARMS:
            fields=grades["groups"][arm]["task_fields"][key]
            row[arm]=all(fields.values())
            for stage in ("draft","final"):
                request=read(OUT/arm/"calls"/f"{key}-{arm}-{stage}.request.json")
                assert request["system"]==versions[arm]["task"]
            for field,value in fields.items():
                row[arm+"_"+field]=value
        rows.append(row)
    assert sum(r["family"]=="mass" for r in rows)==10
    with (OUT/"paired-sources.csv").open("w",encoding="utf8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summaries=[]
    for family in ("all","mass","flow"):
        selected=[r for r in rows if family=="all" or r["family"]==family]
        a=sum(r["fixed"] for r in selected)
        b=sum(r["evolved"] for r in selected)
        both=sum(r["fixed"] and r["evolved"] for r in selected)
        only_a=sum(r["fixed"] and not r["evolved"] for r in selected)
        only_b=sum(r["evolved"] and not r["fixed"] for r in selected)
        neither=len(selected)-both-only_a-only_b
        summaries.append("| "+" | ".join(map(str,[family,f"{a}/{len(selected)}",f"{b}/{len(selected)}",
                                                 both,only_a,only_b,neither]))+" |")
    responses=[]
    attempts=0
    for arm in ARMS:
        attempts+=len(list((OUT/arm/"calls").glob("*.request.json")))
        responses += [read(f) for f in (OUT/arm/"calls").glob("*.response.json")]
    assert attempts==80
    usage={k:sum((r.get("usage") or {}).get(k,0) for r in responses) for k in ("input","cacheRead","output")}
    text=f"""# 冻结持久策略的20源独立评价

2026-11-22，新增批次使用{attempts}/100次请求，收到{len(responses)}份响应。普通输入{usage['input']} tokens、缓存{usage['cacheRead']} tokens、输出{usage['output']} tokens。费用未知，历史账本单列。

consistent50仅有两个独立物理过程，4个视图中3个共享流量过程，原4/4无法排除小样本偶然性。本批冻结同一v3执行循环中的父版fixed和已接受后继evolved，各用两阶段、相同权限和预算。版本在题集公开前锁定，本批没有提案、训练、选优或削弱父版。

题集侧提供称重10、流量10个独立新源，每源一视图。40份真实交件及80条资格判定全部封存后统一评分。以下每行的单位是源输入，两臂共同使用相同源。

| 分组 | 父版完整 | 后继完整 | 两者成功 | 仅父版 | 仅后继 | 两者失败 |
| --- | --- | --- | --- | --- | --- | --- |
{chr(10).join(summaries)}

表格为配对描述性结果，不能把40份交件计为40个独立问题。两个任务族已开发暴露，本批新增的是读数与实例，不能据此宣称跨族收益。每源每臂仅运行一次，模型波动仍存在；后继来自一条两轮轨迹，因此结果也不能代表普遍的学习算法效应。平台修复在两臂固定，任何观察差异均不计为平台修复增益。

本次父版16/20、后继17/20，差值为5个百分点。后继新增成功3个源，同时丢失父版成功的2个源，净增1个；称重总数相同，流量净增1个。该净差同时伴随退化个例，稳定收益仍待更充分证据。保留当前已冻结结论，不按这20源选择新策略或追加调参。

锁摘要、所有封存交件散列、实际请求中的task身份及逐题分母已核验。[事前协议](EXPANDED_PROTOCOL.md) · [独立评分](evidence/expanded100-20261122/independent-grades.json) · [逐源配对](evidence/expanded100-20261122/paired-sources.csv)

离线重放使用python -B expanded_eval.py audit，重建本报告使用python -B report_expanded.py。
"""
    (HOME/"EXPANDED_RESULTS.md").write_text(text,encoding="utf8")
    print("\n".join(summaries))


if __name__=="__main__":
    main()
