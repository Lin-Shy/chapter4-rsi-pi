"""Report all shared-draft slots after independent grading; never calls a model."""
import csv
import json
from collections import Counter
from feedback_compare import HOME, OUT, read, sha


def main():
    grades = read(OUT/'independent-grades.json')
    seal = read(OUT/'results-seal.json')
    assert grades['seal_sha256'] == sha(OUT/'results-seal.json')
    assert grades['plan_sha256'] == sha(OUT/'plan.json')
    for name, digest in seal['files'].items():
        assert sha(OUT/'deliveries'/name) == digest
    groups = grades['groups']
    tasks = read(OUT/'public/tasks.json')
    assert set(groups) == {'draft','old1','old2','new1','new2'}
    def passed(slot, key):
        fields = groups[slot]['task_fields'][key]
        assert set(fields) == {'amount','decision','evidence'}
        return all(fields.values())
    rows = []
    for key in sorted(tasks):
        draft_available = isinstance(read(OUT/'traces'/(key+'-draft.json'))['resolved_artifact'],dict)
        rows.append(dict(source=key, family='mass' if 'balance.csv' in tasks[key]['files'] else 'flow',
            draft_available=draft_available, draft=passed('draft',key),
            **{s:passed(s,key) for s in ('old1','old2','new1','new2')}))
    arm_stats = {}
    for arm in ('old','new'):
        transitions = Counter()
        for r in rows:
            for repeat in (1,2):
                end = r[arm+str(repeat)]
                label = ('draft_unavailable' if not r['draft_available'] else
                         'pass' if r['draft'] else 'fail') + '_to_' + ('pass' if end else 'fail')
                transitions[label] += 1
        arm_stats[arm] = dict(passed=sum(r[arm+str(n)] for r in rows for n in (1,2)),denominator=20,
            transitions=dict(transitions),
            replicate_disagreements=sum(r[arm+'1']!=r[arm+'2'] for r in rows),
            both_repeats_pass=sum(r[arm+'1'] and r[arm+'2'] for r in rows),
            families={f:dict(passed=sum(r[arm+str(n)] for r in rows if r['family']==f for n in (1,2)),
                            denominator=10) for f in ('mass','flow')})
    costs = {}
    for group in ('draft','old','new'):
        paths = [p for p in (OUT/'calls').glob('*.request.json')
                 if p.name.split('-')[1].startswith(group)]
        responses = [read(p.with_name(p.name.replace('.request.','.response.')))
                     for p in paths if p.with_name(p.name.replace('.request.','.response.')).exists()]
        costs[group] = dict(request_slots=len(paths),responses=len(responses),
            response_failures=sum(r.get('httpStatus')!=200 or r.get('stop')=='error' for r in responses),
            missing_responses=len(paths)-len(responses),
            unknown_usage=len(paths)-sum(isinstance(r.get('usage'),dict) for r in responses),
            usage={k:sum((r.get('usage') or {}).get(k,0) for r in responses)
                   for k in ('input','cacheRead','cacheWrite','output')},
            reported_ms=sum(r.get('ms',0) for r in responses),
            unknown_duration=len(paths)-sum('ms' in r for r in responses))
    assert sum(v['request_slots'] for v in costs.values())==50
    paired = {r['source']: (r['new1']+r['new2']-r['old1']-r['old2'])/2 for r in rows}
    summary = dict(physical_sources=10,draft_passes=sum(r['draft'] for r in rows),
        arms=arm_stats,costs=costs,source_mean_differences=paired,
        mean_difference=sum(paired.values())/10,plan_sha256=sha(OUT/'plan.json'),
        independent_grades_sha256=sha(OUT/'independent-grades.json'),rows=rows)
    (OUT/'analysis.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    with (OUT/'paired-sources.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    table=[]
    for arm in ('old','new'):
        a=arm_stats[arm]; t=a['transitions']
        table.append(f"| {arm} | {a['passed']}/20 | {t.get('fail_to_pass',0)} | {t.get('pass_to_fail',0)} | {a['replicate_disagreements']}/10 |")
    cost_table=[]
    for group,c in costs.items():
        u=c['usage']
        cost_table.append(f"| {group} | {c['request_slots']} | {c['response_failures']+c['missing_responses']} | {u['input']} | {u['cacheRead']} | {u['output']} | {c['unknown_usage']} | {c['reported_ms']/1000:.3f} |")
    strata_table=[]
    for name, label in (('equal','等于容量'),('far','明显远于阈值'),('near','阈值邻域')):
        strata=grades['strata']['threshold_distance'][name]
        old=sum(strata['old'+str(n)]['passes'] for n in (1,2))
        new=sum(strata['new'+str(n)]['passes'] for n in (1,2))
        denominator=2*strata['old1']['denominator']
        strata_table.append(f'| {label} | {old}/{denominator} | {new}/{denominator} |')
    report=f'''# 共享草稿的反馈机制对照结果

2026-11-22。独立50次预算全部按预定槽位计数，没有重试、版本接受或持久更新。固定同一task，10独立新源（称重5、流量5）各一草稿，old为冻结v3反馈，new为容差感知候选，各两次独立final。草稿完整交付{summary['draft_passes']}/10。

| 反馈 | 最终完整 | 错→对位置 | 对→错位置 | 源内两次不一致 |
| --- | ---: | ---: | ---: | ---: |
{chr(10).join(table)}

每臂20个最终位置共享10份草稿和10个物理来源；两次重复相关，不作为20个独立问题。逐源以两次成功均值作配对，新减旧平均差为{summary['mean_difference']:+.3f}。该小批只比较整套反馈及最终提示，未分解组件贡献，不能证明稳定泛化、持久策略收益或RSI提升。草稿缺失/非对象情况下的后续表现在机器汇总中单列，不计作既有错误推理被修复。

| 事前阈值分层 | 旧反馈完整 | 新反馈完整 |
| --- | ---: | ---: |
{chr(10).join(strata_table)}

新反馈本批没有显示交付收益。差异仅来自T05（称重）和T10（流量）：两份草稿的水量已正确，但真实水量均比容量高5e-9 L，decision却为release。旧反馈分别修复2/2和1/2，新反馈分别为0/2和0/2。新反馈把两者标为ambiguous并要求从原始记录消歧，最终仍保留错误判断。两臂其他源的成功次数相同；旧反馈只有T10出现两次不一致，新反馈未出现重复不一致，稳定地保留错误也不代表可靠性更高。

这里的ambiguous在信息边界上成立：只知道数值误差容许1e-8 L，无法从报告水量唯一确定阈值哪一侧。但该诊断正确性没有自动转化为模型完成源数据复核。整套提示和反馈共同变化，不能仅凭两个源把差异归因为某一句话或某个字段。题包事前强调阈值邻域，不代表一般任务分布。

| 阶段 | 预定请求 | 失败/无响应 | input | cacheRead | output | 用量未知槽 | 已报告累计秒 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
{chr(10).join(cost_table)}

共享草稿成本仅计一次；实际token消耗可因提示长度不同而不同。未提供货币账单，未上报用量不当作零费用。缺失、解析失败保留完整分母；研究者反馈改造不计为agent自主更新。

下一步不替换正式默认循环，也不追加同样十源以寻找正差。已将“保留报告值的方向信息，但不把它当作源数据真值”具体化为单独的离线后继候选，见[后续设计与核验](FEEDBACK_DIRECTION.md)。它保持容差歧义状态、不改答案，尚无模型执行证据；本批负结果及原候选身份完整保留。新准入草案仍待决定。

[事前协议](FEEDBACK_COMPARE_PROTOCOL.md) · [独立评分](evidence/feedback-compare50-20261122/independent-grades.json) · [逐源配对](evidence/feedback-compare50-20261122/paired-sources.csv) · [完整分类与成本](evidence/feedback-compare50-20261122/analysis.json)

运行python -B feedback_compare.py audit核对冻结实现与原请求重放，python -B report_feedback_compare.py重建本报告。十源现已评价，不将其重新称为未见数据；若据其修改方法，应登记开发暴露。
'''
    (HOME/'FEEDBACK_COMPARE_RESULTS.md').write_text(report,encoding='utf8')
    print(json.dumps({k:v for k,v in summary.items() if k!='rows'},ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
