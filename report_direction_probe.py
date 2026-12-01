"""Report artificial-fixture diagnosis separately from agent-generated baselines."""
import json
import csv
from direction_probe import HOME,OUT,read,sha


def main():
    grades=read(OUT/'independent-grades.json');seal=read(OUT/'results-seal.json')
    assert grades['plan_sha256']==sha(OUT/'plan.json')
    assert grades['seal_sha256']==sha(OUT/'results-seal.json')
    for name,h in seal['files'].items():assert sha(OUT/'deliveries'/name)==h
    groups=grades['groups'];tasks=read(OUT/'public/tasks.json')
    assert set(groups)=={'fixture','base1','base2','direction1','direction2'}
    def success(group,key):return all(groups[group]['task_fields'][key].values())
    rows=[]
    for key,case in sorted(tasks.items()):
        rows.append(dict(source=key,family='mass' if 'balance.csv' in case['files'] else 'flow',
            fixture_correct=success('fixture',key),
            **{g:success(g,key) for g in ('base1','base2','direction1','direction2')}))
    assert len(rows)==12 and sum(r['fixture_correct'] for r in rows)==6
    summaries={}
    for arm in ('base','direction'):
        summaries[arm]=dict(final_passes=sum(r[arm+str(n)] for r in rows for n in (1,2)),denominator=24,
            error_repairs=sum(r[arm+str(n)] for r in rows if not r['fixture_correct'] for n in (1,2)),error_positions=12,
            correct_preserved=sum(r[arm+str(n)] for r in rows if r['fixture_correct'] for n in (1,2)),correct_positions=12,
            correct_damaged=sum(not r[arm+str(n)] for r in rows if r['fixture_correct'] for n in (1,2)),
            field_passes={field:sum(groups[arm+str(n)]['task_fields'][key][field]
                                   for key in tasks for n in (1,2))
                          for field in ('amount','decision','evidence')},
            replicate_disagreements=sum(r[arm+'1']!=r[arm+'2'] for r in rows),
            by_family={f:sum(r[arm+str(n)] for r in rows if r['family']==f for n in (1,2)) for f in ('mass','flow')})
    costs={}
    for arm in ('base','direction'):
        paths=[p for p in (OUT/'calls').glob('*.request.json') if p.name.split('-')[1].startswith(arm)]
        responses=[read(p.with_name(p.name.replace('.request.','.response.'))) for p in paths
                   if p.with_name(p.name.replace('.request.','.response.')).exists()]
        costs[arm]=dict(requests=len(paths),responses=len(responses),
            failed_or_missing=len(paths)-sum(r.get('httpStatus')==200 and r.get('stop')!='error' for r in responses),
            unknown_usage=len(paths)-sum(isinstance(r.get('usage'),dict) for r in responses),
            usage={k:sum((r.get('usage') or {}).get(k,0) for r in responses) for k in ('input','cacheRead','output')},
            reported_ms=sum(r.get('ms',0) for r in responses))
    assert sum(v['requests'] for v in costs.values())==48
    b,d=summaries['base'],summaries['direction']
    compatible_with_future_fixed_harness = d['error_repairs']>b['error_repairs'] and d['correct_damaged']<=b['correct_damaged']
    summary=dict(physical_sources=12,artificial_fixtures=12,model_outputs=48,remaining_budget_unused=2,
        model_generated_baseline=False,arms=summaries,costs=costs,rows=rows,
        observed_more_repairs_without_more_damage=compatible_with_future_fixed_harness,
        source_mean_differences={r['source']:(r['direction1']+r['direction2']-r['base1']-r['base2'])/2 for r in rows},
        same_line_prompt_trials_stopped=True,independent_grades_sha256=sha(OUT/'independent-grades.json'))
    (OUT/'analysis.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    with (OUT/'paired-sources.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    table=[];cost_table=[]
    for arm,label in (('base','保守反馈'),('direction','方向信息后继')):
        s=summaries[arm];c=costs[arm];u=c['usage']
        table.append(f"| {label} | {s['final_passes']}/24 | {s['error_repairs']}/12 | {s['correct_preserved']}/12 | {s['correct_damaged']}/12 | {s['replicate_disagreements']}/12 |")
        cost_table.append(f"| {label} | {c['requests']} | {c['failed_or_missing']} | {u['input']} | {u['cacheRead']} | {u['output']} | {c['unknown_usage']} | {c['reported_ms']/1000:.3f} |")
    outcome=('本批形式上满足“更多错误修复且未增加正确交件破坏”的弱相对观察条件；但修复仅1/12，正确保持仅6/12，不能据此认定可靠可用。本研究保留候选与观察记录，不把它升级为后续默认执行条件。'
             if compatible_with_future_fixed_harness else
             '本批未同时满足“更多错误修复且不增加正确交件破坏”的观察条件，不据本批替换默认循环。')
    report=f'''# 方向信息的受控冲突诊断结果

2026-11-22。独立事前复核通过后使用48/50次请求，余2次未使用，无恢复配额。12份人工诊断草稿由维护侧在模型输出前固定，6份真实错误、6份容差内正确却与报告方向冲突；它们不是模型生成的基线，不把设计的6/12通过率或其中的失败呈现为agent能力。

固定原task，每源同一fixture经保守反馈与方向信息后继各2次独立最终请求；12物理源（称重/流量各6），48模型输出，不是48独立任务。评分沿用原amount/decision/evidence，真值由物理源确定。没有接受、持久更新或新准入。

| 处理 | 最终完整 | 错误修复 | 正确保持 | 正确破坏 | 源内重复不一致 |
| --- | ---: | ---: | ---: | ---: | ---: |
{chr(10).join(table)}

错误修复与正确保持分别以6来源×2重复=12位置为分母。源内相关性保留，逐源配对均值见CSV；人工输入条件不代表自然执行中的冲突分布，也不与上一批自然草稿15/20和12/20合并。处理同时新增方向字段与对应提示，不能分离组件效果。

两次新增成功来自两个来源：T04原本为正确fixture，base仅保持一次而direction两次均保持；T06原本错误，direction仅第一次修复，第二次未保持。唯一错误修复因此没有跨重复复现。其余十源两臂成功次数相同。

水量字段正确为base 13/24、direction 17/24；decision两臂均10/24，evidence均24/24。字段正确与完整交付分开，数值字段增加不能替代完整交付或正确输入保持性。没有无反馈处理或真实自生成草稿，不能把这里的正确fixture破坏率外推为自然执行退化率。

| 处理 | 请求 | 失败/无响应 | input | cacheRead | output | 用量未知 | 累计请求秒 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
{chr(10).join(cost_table)}

未推算货币费用，共享人工fixture没有模型生成费用；模型响应成本与人工构造投入不能混为同一成本指标。

## 事前停止规则与研究取舍

{outcome} 按事前协议，本轮后停止同类工程反馈提示小批，不因正负结果继续改措辞、重跑同源或加样寻找正差。数学上保守的反馈、修复表现和产生有效后继版本的能力是不同对象。

后续研究取舍见[返回RSI主问题的条件](RSI_RETURN_CRITERIA.md)。当前不再生成新的反馈提示后继；原v3保留其既有运行身份，这一选择也不意味着本批比较过v3——本批只有保守反馈与方向后继两臂。

返回RSI主问题时必须固定执行循环、同一agent提出持久修改、真实接受后下一轮加载，并在独立来源评价。当前实跑不能填补接受可靠性或I演化的证据缺口；四源双重复新准入仍待决定。本研究保留该限制，不把工程候选的受控纠错能力冒充递归收益。

[事前协议](DIRECTION_PROBE_PROTOCOL.md) · [独立评分](evidence/direction-probe50-20261122/independent-grades.json) · [逐源配对](evidence/direction-probe50-20261122/paired-sources.csv) · [统计及成本](evidence/direction-probe50-20261122/analysis.json)

本批来源现已评价；后续若用于方法分析或设计，应登记开发暴露，不再称为未见评价。离线复核入口为python -B direction_probe.py audit及python -B report_direction_probe.py，原交件与评分不回写。
'''
    (HOME/'DIRECTION_PROBE_RESULTS.md').write_text(report,encoding='utf8')
    print(json.dumps({k:v for k,v in summary.items() if k!='rows'},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
