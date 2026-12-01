# 第4章领域自演化架构设计：面向爆炸仿真配置与后处理的受限AST微技能递归自改进

更新日期：2026-11-25。本设计对应第 4 章第 4.5 节定型实验（方案 A），正式执行协议见上级目录 [AUTONOMOUS_RSI_PROTOCOL.md](../AUTONOMOUS_RSI_PROTOCOL.md)。此前预置领域计算工具的探索版本已按维护规则清理。

## 1. 设计目标与方法边界

针对前期受控机理受控实验环境（称重与流量双任务族）揭示的三大瓶颈——纯自然语言短提示难以消除数值积分波动、两题单次门槛易饱和或假阳性接受（误接受）、整段重写提示易引发跨任务遗忘——同时严格规避“由研究者预写完整领域算子、智能体仅勾选开关”的先验混杂，本架构固定基座模型模型（`deepseek-v4.1-flash`、`temperature = 0`、`thinking = disabled`）与独立确定性审计器 `V_audit`，将演化空间升级为**纯标准库受限 Python AST 沙箱下的可执行微技能与前置自检协同演化**。

## 2. 模块组成与职责

| 模块文件 | 职责说明 |
| :--- | :--- |
| [genome.py](genome.py) | 内容寻址版本快照 `GenomeVersion` 与父子版本演化链有向无环图存储 `GenomeStore`，绑定不可变 `V_audit` SHA-256 哈希。 |
| [ast_sandbox.py](ast_sandbox.py) | 零预置领域算子的纯标准库受限 Python AST 执行沙箱（仅开放只读 `math` 与基础内置函数，`_tick()` 25,000 步硬上限）及反记忆/防弱化熔断保护机制 `AuditSandboxGuard`。 |
| [sim_memory.py](sim_memory.py) | 面向提案器的自改进记忆库 `SIMStore`（CRSI/SIM），按错误签名索引正负向历史提案并抑制重复失败修改。 |
| [archive_gate.py](archive_gate.py) | 有界非支配前沿档案 `ParetoArchive` 与基础准入校验组件。 |
| [autonomous_benchmark.py](autonomous_benchmark.py) | 覆盖 `dict_repair`、`jwl_charge`、`probe_impulse`、`mesh_cfl_2d`、`routing_preflight` 五大爆炸仿真任务族的 25 题三划分基准（`5 dev / 10 val / 10 test`）与独立 `V_audit` 评分器。 |
| [autonomous_rsi_study.py](autonomous_rsi_study.py) | 缓存父版两阶段行为可归因准入校验、瞬态传输退避双开销记录桥接器 `TransportIsolatedBridge` 与严格等预算三组对照编排器（`Arm-0` 冻结起点 vs `Arm-1` 等预算一次性改进 vs `Arm-2` 多轮递归自改进，全局硬上限 `199` 次逻辑调用）。 |
| [pi_cfd_bridge.mjs](pi_cfd_bridge.mjs) | 对接上级 [water-pi.mjs](../water-pi.mjs)（Pi SDK `1.5.2`）的单进程 JSONL 通信桥。 |
| [test_autonomous_rsi_offline.py](test_autonomous_rsi_offline.py) | 零模型调用完整离线验证套件（沙箱安全、零预置工具依赖、25 题零泄漏与三组对照端到端模拟）。 |
