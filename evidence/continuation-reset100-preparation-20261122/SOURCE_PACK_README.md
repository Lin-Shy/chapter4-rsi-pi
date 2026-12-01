# Carry/reset新源题包与评分隔离

2026-11-22。仅离线准备；独立批次硬上限100已安排，付费执行未恢复。本目录未调用模型、Node、NumPy或节点。未修改历史门槛、策略或成绩。

`source-pack.json` schema为`continuation-reset-source-pack-v1`：

- `development`：ID到case的映射，仅D01，两支共用同一开发输入，实际执行反馈各自生成。
- `evaluation`：T01–T08到case的映射，称重4、流量4，供四个锁定检查点评价；不能提前进入提案或开发反馈。
- `gates`：G01/G02，按原顺序逐字段复制consistent50 round1的两道原gate，不能替换或视为新来源。
- `gate_binding`：原plan相对路径及SHA256、round_index=0、gate_order和原gate列表的规范化哈希。
- 每个case严格只有`contract`、`settings`、`files`，与既有执行入口一致。任务中无reference、评分标签、历史成绩或模型输出。

`scoring-reference.json`使用相同development/evaluation/gates映射，每项有`reference`（amount/decision/evidence）及精确`amount_fraction`。该文件和scoring.py仅供维护与评分；评价reference不得进入模型请求。开发反馈若沿用原协议在提案前给出开发参考，必须由执行侧按原接口显式记录，不能连带释放评价参考。

`source-provenance.json`记录固定公式、家族、暴露和去重清单；`source-pack-lock.json`固定所有产物及构造/评分实现哈希。`verify_source_pack.py`仅标准库，核验11个case的Fraction/Decimal参考一致、任务结构、原gate身份、9条新信号唯一性及历史清单哈希。执行器不应导入构造脚本动态换题。

新任务按固定公式事前生成，不读取模型成绩选题。开发任务预先选为一个流量任务；评价每族各有2个容量高于真值、2个低于真值的普通比较工况，未沿用上一方向探针的人为草稿或阈值冲突。它们是9份不同的合成记录，只有两个已暴露物理任务族；不能将其称为9个独立实测数据源或未见家族。

去重仅覆盖已有evidence下结构化plan.json/tasks.json/source-pack.json清单，按称重原始读数、选定run的排序流量信号（归一单位）比较，忽略记录顺序和容量变体。未读本批模型结果，未扫描外部隐藏测试或未公开加密材料；独立性主张限于该明确范围。开发与评价9源互异，并与原gate分开。

两道历史gate保留其已暴露身份及可能饱和的问题，不改准入来制造接受。四检查点全部评价，原准入内carry/reset仍为单已接受前缀上的条件诊断，不是I增强或完整等累计预算RSI比较。协议、调用入口、失败处理与信息隔离尚待独立事前复核；此题包不授权付费执行。
