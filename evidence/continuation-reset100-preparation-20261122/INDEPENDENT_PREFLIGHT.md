# Carry/reset100 独立事前复核

2026-11-22。题包、起点、协议及调用入口离线复核通过，已执行freeze并写execution-preflight.json。该文件只表示技术审查通过，paid_execution_authorized=false；未创建resume-authorization.json，付费执行仍暂停。

计划SHA256：`8911b0b82b3ee7402003235c42f0754421e9a8cd9a31a6bb7d5c11a159d89769`。
题包SHA256：`0313d15502e55aa995eb93ebd6f5f9606631e3322bdb1fe51a3418ac26550c79`。

起点来自已核验的consistent50接受事件，除task外完全相同；共用D01开发题，反馈分别来自本支执行。原round1两道gate逐字段一致，字段保持与严格增益表达式沿用原实现；未启用四源准入或方向反馈候选。无效候选回退起点，拒绝候选仍评价，四检查点全部保留。8评价来源按源轮转检查点次序，不按成绩选优。

新源校验覆盖9条新信号、11道题的Fraction/Decimal参考、30份历史清单及127条规范化历史信号，未发现重复。只在已声明清单范围内主张记录不同；已知两个合成任务族不成为未见家族。评分参考独立存放，入口只绑定评分文件哈希；评价run_task以development=False执行，不写reference/fields供模型接收。

已运行研究侧86/88/缺件Mock，并用真实新题包、冻结run_task AST另做三场景独立Mock：86、88、86请求，每次32评价位置；核对同支政策/开发反馈、四检查点轮转、缺件完整位置及事件无评价参考。阶段执行和patch检查器在Mock中替代，因此不声称验证了真实Pi、网络或模型响应。实际run入口在缺恢复记录时阻止执行，未导入consistent_study、paired80、NumPy/SciPy，未启动Node或模型。

正常86、每支至多一次格式修订后88，硬上限100，不补余额、不重试已发请求。缺响应保留失败占位，恢复只能复用已存响应；独占运行锁阻止并行实例。正式调用仍必须另有绑定该plan的明确恢复记录与主机恢复条件。本次没有创建该记录，当前calls目录为空。

设计边界保持：一个已接受前缀、固定I、保留task与重置task的条件诊断；不是完整等累计成本RSI比较，也不是I增强。可能再次门槛饱和；新接受也没有再下一轮加载，不能补称形成新承接链。先前历史成本另列，评价分母为8来源，32位置不可当32独立来源。

独立脚本与机器证据：verify_source_pack.py、independent-source-review.json、independent_execution_check.py、independent-execution-review.json。所有本轮工作仅标准库，模型/Node/节点/本地求解调用为0，冻结历史未改。
