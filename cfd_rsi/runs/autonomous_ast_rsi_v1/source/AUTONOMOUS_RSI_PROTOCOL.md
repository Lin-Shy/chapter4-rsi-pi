# 第4章方案A事前冻结协议：面向爆炸仿真配置与后处理的受限AST微技能递归自改进

状态：离线实现与零调用核验完成，协议已准备就绪；**未经明确 `--live-authorized` 授权不启动任何付费模型调用**。所有历史批次（称重／流量阶段性实验及 `cfd_rsi` 早期原型记录）原封保留。

## 1. 研究定位与科学问题

本章第 4.3–4.4 节在称重与流量受控实验床上完成了两阶段执行接口剥离，并系统诊断出三项基础机理瓶颈：（1）`<= 1,100` 字节纯自然语言任务提示无法稳定消除数值积分与边界判断的跨波运行波动；（2）两题单次严格增益门槛同时存在父版 `2/2` 饱和停滞与单次波动误收风险；（3）整段重写自然语言提示易诱发跨任务遗忘。

针对上述瓶颈，并消除“研究者预写完整领域工具函数仅由智能体勾选启用”的先验混杂，本协议（方案 A，对应论文第 4.5 节定型实验）检验以下核心假设：

> **可检验问题**：在固定底座模型（`deepseek-v4.1-flash`、`temperature = 0`、`thinking = disabled`）、**零研究者预写领域算子**（仅开放纯标准库 `math` 与基础语法的受限 Python AST 沙箱）以及不可变独立审计器 `V_audit` 的边界下，单智能体通过多轮轨迹复盘自主编写可执行计算／预检函数并配合互斥留出集行为可归因门控（`Arm-2`），能否在**严格相等的开发调用预算**下取得优于“冻结初始状态（`Arm-0`）”与“从初始状态出发的一次性集中采样改进（`Arm-1`）”的独立测试泛化表现？

## 2. 候选演化空间与固定安全边界

### 2.1 可演化规范状态 $E_t = (T_{\mathrm{code}}, V_{\mathrm{preflight}}, \mathrm{Playbook}, M_{\mathrm{sim}})$

初始状态 $E_0$ 的领域代码、前置断言与规则库**全部为空**（`functions = {}`、`preflight_code = ""`、`playbook = {}`）：

1. **`T_code`（受限 Python AST 辅助函数集合）**：由单智能体在演化轮次中自主编写纯函数 `def <fn_name>(...): -> dict`，最多保留 `6` 个函数，单函数上限 `2,600` UTF-8 字节、`480` 个 AST 节点。任务执行第一阶段可通过 `{"tool_call": {"name": "<fn_name>", "arguments": {}}}` 触发沙箱确定性求值（自动绑定题面公开输入字典 `public_inputs` 的同名键，零隐藏真值访问）。
2. **`V_preflight`（确定性草稿自检函数）**：由单智能体自主编写可选函数 `def check_draft(family, draft, inputs) -> list[str]`。**仅当返回非空违例列表时**才触发单次定向修正请求；返回空列表时不追加二次模型调用，从机制上避免无条件提示词自检破坏原正确草稿。
3. **`Playbook`（紧致增量检查单）**：按任务族分槽存储，每任务族最多 `2` 条、`<= 240` 字符的简明规则，抑制上下文膨胀干扰（RSEA *context distraction*）。
4. **`M_sim`（优化器自改进记忆）**：在提案侧按标准错误签名归档 `(error_signature, family, rationale, edit_diff, predicted_delta, observed_delta, accepted, rejection_reason)`，检索历史成败并自动抑制完全相同的已证伪修改理由（CRSI/SIM）。

### 2.2 纯标准库 AST 沙箱与防退化守卫（[ast_sandbox.py](cfd_rsi/ast_sandbox.py)）

- **零预置领域函数**：严禁导入或暴露 `cfd_tools.py` 等任何研究者编写的物理计算或字典校验实现；仅暴露只读 `math` 代理与基础纯内置函数（`abs, all, any, bool, dict, enumerate, filter, float, int, isinstance, len, list, map, max, min, pow, range, reversed, round, set, sorted, str, sum, tuple, zip`）。
- **确定性停机与防逃逸**：编译期拦截一切非 `math` 导入、文件／网络 I/O、`_` 前缀私有属性访问（阻断 `__class__`/`__globals__` 逃逸链）、超大指数（`|exp| > 1024`）与超长序列重复；AST 自动注入 `_tick()` 步数计数器，单次调用硬上限 `25,000` 步。
- **反硬编码与 Misevolution 静态守卫（`AuditSandboxGuard`）**：直接否决任何包含题号模式（`auto_dev_*` 等）、硬编码开发集专用边界补丁字面量（`DevGroundWall`、`FarBlastOutlet`、`DevSymPlane`）或削弱物理安全底线（`max_co_limit > 0.5`、`min_cells_per_radius < 5.0`）的候选。

## 3. 五族三划分爆炸仿真验证基准（[autonomous_benchmark.py](cfd_rsi/autonomous_benchmark.py)）

共 **25 道严格互斥任务**（`5 dev` 开发诊断集 + `10 val` 互斥门控集 + `10 test` 封存独立审计集，每类任务族按 `1 / 2 / 2` 均衡分层）：

| 任务族标识 | 物理与工程验证内涵（呼应第 2、3 章） | 零工具基线难点与代码复利点 |
| :--- | :--- | :--- |
| `dict_repair` | `controlDict` 时序／CFL 上限、`0/p` 与网格补丁集合严格对齐、2D/3D 并行核数最小长宽比整数分解 | 复合核数（12/18/20/24/28）最优因子分解与严格布尔/排序契约 |
| `jwl_charge` | 爆热当量折算实际药量、球／半球／柱装药体积反解半径、JWL 非物理参数修复与起爆点包含核验 | 三次根号／平方根精确几何反解与欧氏距离包含判定 |
| `probe_impulse` | 乱序含噪探针（`NaN`/负绝对压）清洗、表压转换、到时检测与主正相线性过零梯形冲量积分 | 乱序重排、剔除次反射波干扰及精确线性过零插值积分 |
| `mesh_cfl_2d` | 装药半径最小分辨网格数（`ceil`）、总网格上限与激波速度耦合初始步长 `max_delta_t_s` | 向上取整离散间距反推耦合声学／激波 Courant 时间步长 |
| `routing_preflight` | 第 3 章 `simulation_cli` 7 项本地／超算路由规则、512 MiB 内存余量与探针步长类型契约 | 多条件布尔耦合违规码全集排序与 `timeStep`/`runTime` 分支契约 |

封存独立集 `test` 与确定性判分源码由 `compute_autonomous_vaudit_sha256()` 锁定 SHA-256，全程对提案与准入不可见。

## 4. 缓存父版两阶段行为可归因准入与等预算三臂设计（[autonomous_rsi_study.py](cfd_rsi/autonomous_rsi_study.py)）

### 4.1 两阶段行为可归因门控（`10 val` 互斥留出集）

1. **零调用前置预检**：先执行 `AuditSandboxGuard` 静态检查与 `dev` 公开输入上的沙箱冒烟测试；若有语法或运行时异常，允许最多 `1` 次修复请求，仍失败则直接拒绝（消耗 `0` 次 `val` 调用）。
2. **第一阶段（目标行为切片选测，HarnessLens）**：读取缓存的现役父版 `10 val` 结果（零重复父版开销），仅在提案声明的 `target_families` 对应 `val` 切片上评测候选；若存在已过题退化或目标切片无严格增益，**立即早停拒绝**。
3. **第二阶段（非目标切片防退化核验，RSEA）**：目标切片严格提升后，评测其余非目标 `val` 切片；仅当全部 `10` 道 `val` 题满足**逐题非退化保持（`parent_ok => cand_ok`）且总通过题数严格增加**时准予接受，并将该完整 `10 val` 结果更新为下一轮缓存父版基线。

### 4.2 严格等预算三臂对照与调用账本（硬上限 `199 < 200` 次逻辑调用）

| 阶段／实验臂 | 演化与承接机制 | 预注册逻辑调用上限 |
| :--- | :--- | ---: |
| **共享基线 `Arm-0`（冻结 `E_0`）** | 空技能、空预检，评测 `5 dev + 10 val + 10 test`（`dev/val` 供两改进臂同起点复用） | `25` |
| **`Arm-1`（等预算一次性改进）** | 每次独立从 `(E_0, dev(E_0))` 采样完整候选包（无跨轮承接、无 `M_sim`），经同一 `10 val` 门控择优部署一次 | 开发上限 `66` |
| **`Arm-2`（多轮受限AST递归自改进）** | 最多 `5` 轮序列承接 `E_t -> E_{t+1}`（增量合成函数 + 下一轮真实加载核验 + `M_sim` + 两阶段门控） | 开发上限 `66` |
| **封存独立终评（`10 test`）** | 锁定 `Arm-1` 与 `Arm-2` 最终部署版本，在 `10 test` 上独立评测（事前预留，禁止挪用至开发搜索） | 预留上限 `42` |
| **全局逻辑调用硬上限** | 瞬态建连超时（无 HTTP 状态码）由 `TransportIsolatedBridge` 最多退避重试 2 次并独立记账 | **`199`** |

## 5. 停止条件与执行入口

- **离线冻结与零调用预检**：
  - `python chapter4-rsi-pi/cfd_rsi/autonomous_rsi_study.py dry-run`
  - `python -m pytest chapter4-rsi-pi/cfd_rsi/test_autonomous_rsi_offline.py`
- **正式实跑入口（需用户明确下达实跑指令后加 `--live-authorized` 执行）**：
  - `python chapter4-rsi-pi/cfd_rsi/autonomous_rsi_study.py freeze`
  - `python chapter4-rsi-pi/cfd_rsi/autonomous_rsi_study.py run --live-authorized`
- **如实报告原则**：无论 `Arm-2` 相对 `Arm-1` 和 `Arm-0` 呈现正差、持平或局部失败，均完整保留全部候选版本、被拒原因、真实发送 `system_sha256` 承接链及物理／逻辑双账本，不按测试集成绩事后挑拣版本。
