# 字段类型及一致性反馈下的两轮版本继承

2026-11-22，本批使用46/50次请求，独立评价固定24次，42次与46次旧开销记录分别保留。普通输入26248 tokens、缓存读取640 tokens、输出3328 tokens，实际费用未知。

研究者在v3两阶段循环中明示evidence字符串数组等字段类型，并反馈草稿内部的数值／容量判断、见证与amount矛盾。该诊断不读取参考量、不改写交付产物。previous使用原父版加v2循环，fixed使用原父版加v3循环，evolved使用v3下两轮版本继承后的策略。三检查点每任务均两请求。

## 版本继承

第一轮Pi自主task补丁保持原正确字段并新增完整交付，按协议接受。第二轮实际加载此版本再执行、提案，候选未保持原正确字段且无完整交付增量，故拒绝。最终版本为775007a1dedbcf6e4002e5587aafa9783eb1ab4659d59a3d9e8e22c178bcd2f1。开发及独立请求的system均核对为对应冻结task。研究者接口变化与Pi生成指令分别保留。

开发第一轮父版1/2、候选2/2完整交付；第二轮当前版2/2、候选1/2。该版本继承链证明接受版本进入下一轮，第二轮失败保留。独立previous为3/4、fixed与evolved均4/4，本次没有观察到持久策略相对于同循环父版的增量。接口对照的一个任务差异也受小样本与模型波动限制。

## 独立结果

| 检查点 | 草稿完整 | 最终完整 | amount正确 | decision正确 | evidence正确 |
| --- | --- | --- | --- | --- | --- |
| previous | 1/4 | 3/4 | 3/4 | 4/4 | 4/4 |
| fixed | 1/4 | 4/4 | 4/4 | 4/4 | 4/4 |
| evolved | 1/4 | 4/4 | 4/4 | 4/4 | 4/4 |

最终成绩由维护侧统一评分；草稿是评分后的研究侧公开输入复算，相同复算与全部12份最终成绩一致。版本锁、结果封存、所有交付产物散列及版本继承身份已核验。独立材料只有两个物理过程，三个流量视图共享一个过程，不能作为三个独立物理实例。

previous与fixed比较字段明示和内部矛盾反馈这一组合，不能分离两个成分。fixed与evolved固定执行循环，仅有持久任务指令变化，但只有一条两轮轨迹和小规模独立输入，模型波动与开发接受选择限制归因。开发接受本身不代表独立收益。

[事前协议](CONSISTENT_PROTOCOL.md) · [独立评分](evidence/consistent50-20261122/independent-grades.json) · [逐轮事件](evidence/consistent50-20261122/events/) · [请求开销记录](evidence/consistent50-20261122/calls/)

离线复核运行python -B consistent_study.py audit-dev、python -B consistent_study.py audit-eval、python -B report_consistent.py。正常入口回归为python -B regress_consistent.py。
