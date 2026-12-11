# 第4章分层协同自演化预注册实验设计（`ch4-hierarchical-coevo-rsi-v3`）

状态：第一步代码与双层基准已冻结（零模型 API 请求已核验，绑定加密清单 [v3_frozen_manifest.json](cfd_rsi_v3/v3_frozen_manifest.json)）。历史 `v1/v2` 与第一阶段冻结证据原件保持只读不动。

## 1. 升级目标与研究问题

针对前期 25 题实验中独立测试分母偏小（10 题）、题干明文提供公式易引发“伪代码翻译”质疑、单次 `1,200` tokens 窗口导致一次性改进组截断归零以及单链贪心缺乏跨层复用与验证器演化等问题，本实验设计在锁定单一基座模型 `DeepSeek-v4.1-flash` 与基础沙箱权限边界的前提下，构建 **136 题双层递进混合基准** 与 **分层协同自演化框架**：

1. **依赖图感知的分层受限 AST 微技能组合复用（DAG-Scoped Compositional Skill Synthesis）**：通过显式 `depends_on` 有向无环图与拓扑闭包按需挂载，支持 L2/L3 复合任务直接调用 L1 已演化词法解析与物性计算纯函数，同时对非关联分支保持零上下文注入；
2. **微技能与可执行前置验证器协同演化及正负反例双向资格审计（Skill–Verifier Co-Evolution）**：智能体同步演化可执行前置自检函数 `check_family_output` 驱动任务内单步自修正，并通过开发训练集已验证正例（零假阴性误拒绝约束）与合成结构/物理越界反例（反例拦截率无退化约束）阻断验证器退化；
3. **自改进记忆引导的有界 Pareto 版本演化树与正交分支归并（Memory-Guided Pareto Evolution Tree & DAG Merge）**：综合互斥准入集通过率、原正确字段保持率与单题 token 效率维护非支配前沿，结合结构化自改进记忆抑制重复失败提案，并将互补分支在无符号冲突条件下自动归并。

## 2. 136 题双层递进混合评测集

- **第一层：120 题原生工程原件三级组合离线基准**（[hierarchical_benchmark.py](cfd_rsi_v3/hierarchical_benchmark.py)，固定独立审计程序哈希 `d8c970d0cd0f1b2e85ebd7a7221ea4c2b1b7f9da570524725ce936d0143bb6cb`）：
  - 移除明文分步公式与扁平 JSON 参数绑定，全部采用含 `FoamFile` 头、注释与 `$` 宏引用的原生 `OpenFOAM`/`blastFoam` 多文件输入；
  - 覆盖 L1（单组件词法/物性/探针清洗 3 族 × 15 题 = 45 题）、L2（渐变网格激波步长、多探针比例距离定律、崩溃日志根因与资源路由 3 族 × 15 题 = 45 题）、L3（五文件前置一致性合成、运行后配置–日志–探针联合验收 2 族 × 15 题 = 30 题）；
  - 严格互斥三划分：开发诊断训练集 `16` 题（每族 2 题）、互斥开发准入集 `24` 题（每族 3 题）、封存独立测试集 `80` 题（每族 10 题，共 `570` 个逐项核验字段）。
- **第二层：16 题 Linux 轻量真实求解闭环迁移集**（[linux_real_transfer.py](cfd_rsi_v3/linux_real_transfer.py)，真值探针参考见 [reference_real_probes_16.json](cfd_rsi_v3/reference_real_probes_16.json)）：
  - 零开发接触，涵盖一维激波管、二维自由场爆炸、二维刚性壁面反射与障碍物绕射 4 类物理模板各 4 题；
  - 在 `tencent_agent_4c8g` 的 `/tmp/ch4-rsi-transfer-*` 独立临时沙箱单核运行真实 `blockMesh -> checkMesh -> setFields -> blastFoam`（`<= 2 GiB`、`<= 45 s`，零接触第3章目录，零超算提交，运行后自动清理），按网格合格、装药初始化、求解器正常收敛、多探针单调传播与超压峰值误差 `MAPE <= 10%` 五阶段闭环核验。

## 3. 四组等预算主对照与四组单因素正交消融配置

单次最大输出窗口统一放宽至 **`4,096` tokens**（上下文窗口 `32,768` tokens，独立桥接器 [pi_v3_bridge.mjs](cfd_rsi_v3/pi_v3_bridge.mjs)），全局逻辑请求硬上限设为 **`3,200`** 次：

| 组别标识 | 实验角色与机制配置 | 开发请求上限 | 独立评价范围 |
| :--- | :--- | ---: | :--- |
| `B0_zero_shot` | 冻结起点基线组（空白沙箱与通用提示 $E_0$） | `0` | `80 test`（含二次复测 $\mathrm{pass}^2$）+ `16 real` |
| `B1_textual_playbook` | 纯文本反思与规则演化组（仅演化自然语言规程 $\Pi_t$，禁用代码与验证器） | `140` | `80 test` + `16 real` |
| `B2_oneshot_4096` | 充足窗口等预算一次性集中代码合成组（每次从 $E_0$ 独立全量生成并择优部署一次） | `140` | `80 test` + `16 real` |
| `Ours_seed1/2/3` | 本文分层协同自演化组（3 条独立演化轨迹，全机制启用） | `140 × 3` | `80 test`（含二次复测 $\mathrm{pass}^2$）+ `16 real` |
| `Abl1_no_dag_composition` | 单因素消融：关闭跨族依赖图组合（退化为严格单族技能隔离） | `140` | `80 test` |
| `Abl2_no_coevo_verifier` | 单因素消融：关闭可执行前置验证器协同演化与任务内自修正 | `140` | `80 test` |
| `Abl3_no_pareto_merge` | 单因素消融：关闭有界 Pareto 演化树与正交分支归并（退化为单链贪心更新） | `140` | `80 test` |
| `Abl4_no_sim_memory` | 单因素消融：关闭结构化自改进记忆检索与重复失败前置阻断 | `140` | `80 test` |

## 4. 离线验证与冻结复核入口

```powershell
node chapter4-rsi-pi/cfd_rsi_v3/pi_v3_bridge.mjs --smoke-offline
python -B -m pytest chapter4-rsi-pi/cfd_rsi_v3/test_hierarchical_rsi_v3_offline.py -v
python -B chapter4-rsi-pi/cfd_rsi_v3/freeze_v3_protocol.py
```
