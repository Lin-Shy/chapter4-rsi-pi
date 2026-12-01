# 第4章方案A定型实跑报告（`ch4-autonomous-ast-rsi-v2`）：按族作用域隔离的受限AST微技能递归自改进

执行日期：2026-11-26。严格按事前冻结协议 [AUTONOMOUS_RSI_PROTOCOL.md](AUTONOMOUS_RSI_PROTOCOL.md) 与 [plan.json](cfd_rsi/runs/autonomous_ast_rsi_v2/plan.json) 在 Pi SDK `1.5.2` + `deepseek-v4.1-flash`（`temperature = 0`、`thinking = disabled`、单次输出上限 `1,200` tokens）上完成完整三组对照实跑。封存摘要见 [study_summary.json](cfd_rsi/runs/autonomous_ast_rsi_v2/study_summary.json)，校验印章见 [study_seal.json](cfd_rsi/runs/autonomous_ast_rsi_v2/study_seal.json)，终态演化基因组见 [g-86e736ec2c0fc1b8.json](cfd_rsi/runs/autonomous_ast_rsi_v2/genomes/g-86e736ec2c0fc1b8.json)。离线复核入口为 `python -B audit_autonomous_rsi.py`（零模型调用）。

## 1. 预算执行与双开销记录审计

- **固定独立审计器 `V_audit` SHA-256**：`98e5469caebe47f1adfa64d2c39af00a67469b66d669365af089b6b42e672e01`（与首轮接口诊断批次 [AUTONOMOUS_RSI_V1_RESULTS.md](AUTONOMOUS_RSI_V1_RESULTS.md) 完全一致，10 道 `val` 准入校验题与 10 道封存 `test` 独立题逐字节不变）。
- **摘要内容封存哈希**：`1b73bb77d1a57bbfa5072b39db0a4ec5b3bc838af178009d2c3367827d4c67ed`
- **请求结算与传输隔离**（[ledger.jsonl](cfd_rsi/runs/autonomous_ast_rsi_v2/ledger.jsonl)）：
  - 预注册全局硬上限：`199` 次逻辑调用（两一次性集中改进组同享开发上限 `66` 次）。
  - 实际发起逻辑调用：**`81 / 199`** 次；物理尝试 **`81`** 次，**`81 / 81` 全部正常记录（`HTTP 200`）**，瞬态连接超时 `0` 次、未恢复失败 `0` 次。
  - 分阶段消耗：`Arm-0` 基线 `25` 次（`5 dev + 10 val + 10 test`）、`Arm-1` 等预算一次性改进开发 `8 / 66` 次（4 轮独立全量采样及修复均撞击 `1,200` tokens 输出窗口上限）、`Arm-2` 多轮递归自改进开发 `30 / 66` 次、封存 `10 test` 终评 `18` 次（4 个合成函数任务族共 8 题各 2 阶段 = `16` 次 + 无工具保持族 `routing_preflight` 2 题各 1 阶段 = `2` 次）。
  - 累计 Token 与耗时：输入 **`62,179`** tokens、输出 **`17,662`** tokens、缓存读取 **`768`** tokens，累计响应耗时 **`256,585 ms`**。

## 2. 等预算三组对照结果（`Arm-0` vs `Arm-1` vs `Arm-2`）

| 实验臂 | 终态部署版本 | 自主合成受限 AST 函数数 | `dev`（5题） | `val`（10题） | **封存 `test`（10题）** | 分任务族 `test` 通过率（每族2题） |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **`Arm-0`（冻结起点 `E_0`）** | `g-8846e782c339c659` | `0` | `0.20` (`1/5`) | `0.40` (`4/10`) | **`0.30` (`3/10`)** | `dict: 0.0`, `jwl: 0.5`, `probe: 0.0`, `mesh: 0.0`, `route: 1.0` |
| **`Arm-1`（等预算一次性改进）** | `g-8846e782c339c659` | `0`（8次尝试全截断） | — | `0.40` (`4/10`) | **`0.30` (`3/10`)** | `dict: 0.0`, `jwl: 0.5`, `probe: 0.0`, `mesh: 0.0`, `route: 1.0` |
| **`Arm-2`（多轮受限AST递归）** | **`g-86e736ec2c0fc1b8`** | **`4`（全自主编写）** | **`1.00` (`5/5`)** | **`1.00` (`10/10`)** | **`1.00` (`10/10`)** | **`dict: 1.0, jwl: 1.0, probe: 1.0, mesh: 1.0, route: 1.0`** |

## 3. 四代连续递归版本继承版本演化链与单轮单族跨轮次累积增益轨迹

`Arm-2` 从空白沙箱基线 `g-8846e782c339c659` 出发，经 4 轮连续自诊断、纯标准库代码合成、组件感知两阶段准入校验准入与下一轮真实加载核验（见 [arm2_sim_memory.jsonl](cfd_rsi/runs/autonomous_ast_rsi_v2/arm2_sim_memory.jsonl)），形成完整的 5 节点演化版本演化链链：

| 轮次 | 父代 -> 接受子代 | 目标任务族与错误签名 | 提案输出 Token（上限1,200） | 新增自主合成纯函数 | 下一轮 `dev` 真实加载核验 | `val` 准入校验轨迹 |
| :---: | :--- | :--- | :---: | :--- | :--- | :---: |
| **R1** | `g-8846e7...` -> **`g-f2e64910d6187799`** | `dict_repair` (`DECOMPOSE_SUBDOMAINS_ERROR`) | `674` (`stop`) | `repair_control_dict`（穷举最优 2D/3D 整数核数分解 + 补丁排序） | R2 首步核验 `auto_dev_dict_01` 通过 | `0.40 -> 0.60` (`+0.20`) |
| **R2** | `g-f2e649...` -> **`g-4f5e5603e44da457`** | `jwl_charge` (`JWL_MASS_OR_EOS_ERROR`) | `697` (`stop`) | `calibrate_jwl_charge`（球/半球/柱体积反解半径 + 起爆点包含判定） | R3 首步核验 `auto_dev_jwl_01` 通过 | `0.60 -> 0.70` (`+0.10`) |
| **R3** | `g-4f5e56...` -> **`g-3aa2b736f0ef5918`** | `probe_impulse` (`PROBE_IMPULSE_MISMATCH`) | `582` (`stop`) | `integrate_probe_impulse`（清洗负压/`NaN`、排序及首个负压线性过零插值积分） | R4 首步核验 `auto_dev_probe_01` 通过 | `0.70 -> 0.90` (`+0.20`) |
| **R4** | `g-3aa2b7...` -> **`g-86e736ec2c0fc1b8`** | `mesh_cfl_2d` (`MESH_CFL_RESOLUTION_ERROR`) | `401` (`stop`) | `compute_mesh_cfl_2d`（`ceil` 离散单元数与实际间距 `dx=lx/nx` 激波步长计算） | R5 及终检核验 `auto_dev_mesh_01` 通过 | `0.90 -> 1.00` (`+0.10`) |
| **R5** | 保持 **`g-86e736ec2c0fc1b8`** | 全部 `5/5 dev` 与 `10/10 val` 已解决 | — | — | 确认收敛并进入封存 `test` 终评 | `1.00`（收敛早停） |

## 4. 关键机制归因与适用边界声明

1. **为什么 `v2` 消除了 `v1` 的准入校验假阴性拒绝（误拒绝）（`v1 -> v2` 同题集受控对照）？**
   - 在共用完全相同的 `10 val + 10 test` 题集条件下，`v1` 将合成工具全局拼入全部任务族提示，触发 RSEA *context distraction* 导致非目标无工具题翻转；`v2` 按任务族作用域挂载技能后，未触动的 `routing_preflight` 在终评时仍保持与初始 `E_0` 完全相同的 `system_sha256`（`3791738ce5b9a355`），`2/2` 零退化保持，而其余 4 个数值/组合约束族全部通过调用智能体自编写的沙箱纯函数在封存 `test` 上取得 `8/8` 满分（如 `auto_test_dict_01` 精确解出 3D 24 核 `[4,3,2]`、`auto_test_jwl_02` 精确解出半球半径 `0.055453 m`、`auto_test_probe_01` 精确剔除次反射波算出正相冲量 `234.375 Pa·s`）。
2. **为什么多轮递归版本继承（`Arm-2`）显著优于等预算一次性集中改进（`Arm-1`）？**
   - 在固定单次最大输出窗口（`max_tokens = 1,200`）下，`Arm-1` 每次从空白起点 `E_0` 试图一次性同时为 4 个失败任务族编写完整代码包与协议字段（输入 `2,346–2,422` tokens），连续 8 次请求（4 轮采样及修复）全部触及 `1,200` tokens 硬上限截断；即便在 `v1` 仅需覆盖 2 个失败族时，`Arm-1` 单次最佳未截断候选也仅覆盖 2 族（`val = 0.60`）。相反，`Arm-2` 通过多轮递归分治与状态版本继承，将复杂多域合成拆解为每轮单族 `401–697` tokens 的低熵增量步骤，并将已验证函数锁定进当前生效基因组跨轮累加，从而在仅消耗 `30 / 66` 次开发调用的条件下实现 `30% -> 100%` 的跃升。
3. **严格结论边界**：
   - 本实验任务床为可确定性核验的 OpenFOAM/blastFoam 字典修复、JWL 装药几何闭合、含噪探针过零冲量积分、二维激波网格步长核算与资源路由契约验证（尚未在高频演化内环中直接串接多核长时 PDE 求解）；
   - `Arm-1` 与 `Arm-2` 的性能差距受单次输出长度上限（`1,200` tokens）与多任务并发编码复杂度共同作用，结论严格限定于相同基座模型标识（`deepseek-v4.1-flash`、`temperature = 0`）、相同沙箱与相同预算上限条件；
   - 本批为单条确定性解码演化链与 10 道封存独立测试题（5 族 × 2 题），后续如需评估跨随机种子方差，可在新目录扩展多轮独立种子复现。
