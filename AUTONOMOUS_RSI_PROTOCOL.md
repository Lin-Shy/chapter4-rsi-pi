# 第4章方案A事前冻结协议（`ch4-autonomous-ast-rsi-v2`）：按任务族作用域隔离的受限AST微技能递归自改进

状态：`v2` 协议已定型；首轮接口诊断批次 `v1`（`104` 次调用）原件与冻结源码快照完整归档于 `cfd_rsi/runs/autonomous_ast_rsi_v1/source/` 与 [AUTONOMOUS_RSI_V1_RESULTS.md](AUTONOMOUS_RSI_V1_RESULTS.md)。**两版共用完全相同的 10 道 `val` 准入校验题、10 道封存 `test` 独立题及不可变 `V_audit` 哈希 `98e5469caebe47f1adfa64d2c39af00a67469b66d669365af089b6b42e672e01`**。

## 1. 从 `v1` 诊断到 `v2` 定型的三项精确接口升级

首轮 `v1` 实测证明单智能体能从空白 AST 沙箱自主合成 `probe_impulse` 与 `mesh_cfl_2d` 纯函数并将验证集 `val` 由 `0.30` 翻倍至 `0.60`，同时定位了阻断准入的三项平台契约缺陷。`v2` 在保持**零研究者预写领域算子**的前提下完成针对性修复：

1. **按任务族作用域隔离挂载技能（消除跨族 *Context Distraction*）**：`render_task_system_prompt(genome, task.family)` 仅向当前任务挂载 `family == task.family`（或显式 `"general"`）的函数签名与规则；未修改的非目标任务族保持与父版逐字节一致的执行摘要（`slice_execution_digest`），彻底消除局部代码新增对无关无工具任务族的上下文干扰。
2. **`stop == 'length'` 截断显式捕获 + `Arm-2` 单轮单族增量合成**：`extract_proposal_json` 直接识别 `1,200` tokens 截断与缺失顶层键并触发紧凑修复；`Arm-2` 每轮严格聚焦 **1 个未通过任务族**生成增量函数（约 `400–550` tokens），避免双函数并发生成撞击 `1,200` tokens 输出窗口，并将所有接受与拒绝候选完整持久化写入至 `candidates/`。
3. **对齐开发集 `dev` 的多约束代表性**：将 `dev` 中的 `dict_repair` 与 `jwl_charge` 分别对齐为 3D 36 核平衡因子分解与半球装药（不改动任何 `val`、`test` 题目及 `V_audit` 判分源码），消除 `v1` 单题开发盲区。

## 2. 严格等预算三组对照与调用开销记录（硬上限 `199 < 200` 次逻辑调用）

| 阶段／实验臂 | 演化与版本继承机制 | 预注册逻辑调用上限 |
| :--- | :--- | ---: |
| **共享基线 `Arm-0`（冻结 `E_0`）** | 空技能、空预检，评测 `5 dev + 10 val + 10 test`（`dev/val` 供两一次性集中改进组同起点复用） | `25` |
| **`Arm-1`（等预算一次性改进）** | 每次独立从 `(E_0, dev(E_0))` 采样完整候选包（无跨轮迭代延续、无 `M_sim`），经同一 `10 val` 两阶段准入校验择优部署一次 | 开发上限 `66` |
| **`Arm-2`（多轮受限AST递归自改进）** | 最多 `6` 轮单族增量版本继承 `E_t -> E_{t+1}`（下一轮真实加载核验 + `M_sim` 失败抑制 + 组件影响感知两阶段准入校验） | 开发上限 `66` |
| **封存独立终评（`10 test`）** | 锁定 `Arm-1` 与 `Arm-2` 最终部署版本，在 `10 test` 上独立评测（事前预留，禁止挪用至开发搜索） | 预留上限 `42` |
| **全局逻辑调用硬上限** | 瞬态建连超时（无 HTTP 状态码）由 `TransportIsolatedBridge` 最多退避重试 2 次并独立记账 | **`199`** |

## 3. 执行与复核入口

- 离线全套回归：`python -B -m pytest chapter4-rsi-pi/cfd_rsi/test_autonomous_rsi_offline.py -v`
- 冻结 `v2` 计划与源码快照：`python -B chapter4-rsi-pi/cfd_rsi/autonomous_rsi_study.py freeze`
- 授权启动真实三组对照实跑：`python -B chapter4-rsi-pi/cfd_rsi/autonomous_rsi_study.py run --live-authorized`
