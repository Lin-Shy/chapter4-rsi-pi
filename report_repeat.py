"""Compare all paired sources across two prespecified full evaluation waves."""
import csv
from repeat_eval import OUT,HOME,ARMS,read,sha


def main():
    first=HOME/"evidence/expanded100-20261122"
    grades=[read(root/"independent-grades.json") for root in (first,OUT)]
    assert grades[1]["lock_sha256"]==sha(OUT/"versions.json")==sha(first/"versions.json")
    assert grades[1]["seal_sha256"]==sha(OUT/"repeat-results-seal.json")
    for f,h in read(OUT/"repeat-results-seal.json")["files"].items():
        assert sha(OUT/"repeat-results"/f)==h
    tasks=read(OUT/"repeat-public/tasks.json")
    assert sha(OUT/"repeat-public/tasks.json")==sha(first/"expanded-public/tasks.json")
    rows=[]
    for key,case in tasks.items():
        row=dict(id=key,family="mass" if "balance.csv" in case["files"] else "flow")
        for arm in ARMS:
            assert read(OUT/arm/"calls"/f"{key}-{arm}-draft.request.json")==read(first/arm/"calls"/f"{key}-{arm}-draft.request.json")
            for wave,grade in enumerate(grades,1):
                row[f"{arm}{wave}"]=all(grade["groups"][arm]["task_fields"][key].values())
        rows.append(row)
    with (OUT/"repeat-pairs.csv").open("w",encoding="utf8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    waves=[]
    for wave in (1,2):
        a,b=f"fixed{wave}",f"evolved{wave}"
        waves.append([wave,sum(r[a] for r in rows),sum(r[b] for r in rows),
                      sum(r[a] and r[b] for r in rows),
                      sum(r[a] and not r[b] for r in rows),
                      sum(r[b] and not r[a] for r in rows),
                      sum(not r[a] and not r[b] for r in rows)])
    transitions=[]
    for arm in ARMS:
        a,b=f"{arm}1",f"{arm}2"
        transitions.append([arm,sum(r[a] and r[b] for r in rows),
                            sum(not r[a] and not r[b] for r in rows),
                            sum(r[a] and not r[b] for r in rows),
                            sum(not r[a] and r[b] for r in rows)])
    stable_fixed=sum(r["fixed1"] and not r["evolved1"] and r["fixed2"] and not r["evolved2"] for r in rows)
    stable_evolved=sum(r["evolved1"] and not r["fixed1"] and r["evolved2"] and not r["fixed2"] for r in rows)
    responses=[read(f) for arm in ARMS for f in (OUT/arm/"calls").glob("*.response.json")]
    attempts=sum(len(list((OUT/arm/"calls").glob("*.request.json"))) for arm in ARMS)
    assert attempts==80
    usage={k:sum((r.get("usage") or {}).get(k,0) for r in responses) for k in ("input","cacheRead","output")}
    table=lambda data:"\n".join("| "+" | ".join(map(str,row))+" |" for row in data)
    report=f"""# 同策略同20源的全量重复推理

2026-11-22，第二波使用80/100次请求，收到{len(responses)}份响应。普通输入{usage['input']} tokens、缓存{usage['cacheRead']} tokens、输出{usage['output']} tokens，费用未知。第一波80次保留原账本。

第二波对全部20源重复，版本、公开文件和每个初次请求均与第一波逐字一致。最终请求因草稿执行结果变化而可能不同。所有输入均保留，没有开发、重新提案、择题或调参。评分由维护侧在第二波封存后统一完成。

| 波次 | 父版完整/20 | 后继完整/20 | 两者成功 | 仅父版 | 仅后继 | 两者失败 |
| --- | --- | --- | --- | --- | --- | --- |
{table(waves)}

| 策略 | 两波均成功 | 两波均失败 | 成功转失败 | 失败转成功 |
| --- | --- | --- | --- | --- |
{table(transitions)}

跨两波均为父版独赢的源有{stable_fixed}个，均为后继独赢的源有{stable_evolved}个。重复稳定性应结合上述双向变化判断，不能把任意一波的较好成绩选为最终成绩。

后继相对父版的净差由第一波+1源变为第二波−1源；两波父版和后继合计均30/40个源次成功。父版跨波翻转4源，后继翻转6源，均大于原先1源的净差。当前独立比较不支持稳定持久策略收益，原先单波正差应作为描述性观察保留。该复测没有把波动精确归因于服务或模型内部随机性。

仍为称重10源、流量10源，共20个独立物理过程。两波合计80份交件不代表80个独立问题。重复变化包含模型执行及时间／服务波动，服务权重散列未知，无法精确分解原因。本次只估计同源执行稳定性，泛化范围仍限于开发暴露的两任务族；后继也只来自一条两轮改进轨迹。

版本与交件封存散列、原始请求一致性和逐源配对均核验，离线重放通过。[事前协议](REPEAT_PROTOCOL.md) · [第二波独立评分](evidence/repeat100-20261122/independent-grades.json) · [两波逐源配对](evidence/repeat100-20261122/repeat-pairs.csv)

离线复核运行python -B repeat_eval.py audit及python -B report_repeat.py。
"""
    (HOME/"REPEAT_RESULTS.md").write_text(report,encoding="utf8")
    print(table(waves))
    print(table(transitions))
    print(dict(stable_fixed=stable_fixed,stable_evolved=stable_evolved))


if __name__=="__main__":
    main()
