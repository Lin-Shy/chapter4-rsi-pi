# 第4章单 agent 递归自改进

第4章的开发框架为 Pi。本目录集中维护[研究设计](DESIGN.md)、[开发任务](tasks/README.md)、[题集](benchmarks/README.md)、实现和验证记录。Pi 使用项目本地依赖与独立会话。

## 真实模型实验

2026-12-05 新增面向 136 题双层递进原生 OpenFOAM/blastFoam 基准的[分层协同自演化全量实证（v3）](HIERARCHICAL_COEVO_RSI_V3_RESULTS.md)，严格遵循[预注册实验设计](HIERARCHICAL_COEVO_RSI_V3_PROTOCOL.md)与加密清单 [v3_frozen_manifest.json](cfd_rsi_v3/v3_frozen_manifest.json)（不可变 `V_audit` 哈希 `d8c970d0cd0f1b2e85ebd7a7221ea4c2b1b7f9da570524725ce936d0143bb6cb`，16 题 Linux 真实 `blastFoam` 探针真值哈希 `5938e704854fdecd72b4107b7d459647e9f708eb7d095d72f0f4fe5f3f10c345`）。在放宽至 `4,096–8,192` tokens 充足输出窗口下完成四主对照、3 独立演化轨迹、4 正交消融、互补前沿正交归并、`80 test` 二次复测 $\mathrm{pass}^2$ 与 16 题 Linux `/tmp` 隔离真实求解迁移（两批正常记录 `3,071/3,200` 次）：冻结基线 `B0` 与纯文本规则演化 `B1` 均仅 `6.25%`（`5/80`），一次性集中合成 `B2` 仅 `8.75%`（`7/80`，字段退化 `10.5%`）；本文 3 轨迹均值 `17.50% ± 3.31%`，互补前沿正交归并后达 **`32.50%`（`26/80`，570 字段 `71.9%`，L2 层 `63.3%`，$\mathrm{pass}^2=32.50\%$、翻转率 `0.0%`）**；四组消融均验证 `-6.25` 至 `-13.75` 个百分点因果退化；16 题真实求解收敛率由 `25.0%` 提至 `37.5%`。离线复核入口：`python -B chapter4-rsi-pi/cfd_rsi_v3/audit_v3_results.py`。

2026-11-26 新增面向爆炸仿真配置与后处理的[受限AST微技能递归自改进定型实验（方案A v2）](AUTONOMOUS_RSI_V2_RESULTS.md)，严格遵循[事前冻结协议](AUTONOMOUS_RSI_PROTOCOL.md)与纯标准库沙箱边界（零研究者预写领域计算函数，独立审计器哈希 `98e5469caebe47f1adfa64d2c39af00a67469b66d669365af089b6b42e672e01`）。全批使用 `81/199` 次逻辑调用（`81/81` 正常记录、零传输超时）：冻结起点 `Arm-0` 在封存独立集 `test` 上为 `3/10`；等预算一次性集中改进 `Arm-1` 因多族并发生成连续触及 `1,200` tokens 输出上限截断保持 `3/10`；多轮单族增量递归自改进 `Arm-2` 经 4 代连续版本继承自主合成 4 个纯标准库函数（`repair_control_dict`、`calibrate_jwl_charge`、`integrate_probe_impulse`、`compute_mesh_cfl_2d`），验证集由 `4/10` 单调升至 `10/10`，封存独立集 `test` 达 **`10/10`**。前序首轮[全局提示注入诊断批次（v1）](AUTONOMOUS_RSI_V1_RESULTS.md)使用 `104/199` 次调用，实证捕捉到跨族上下文干扰（`val` 由 `3/10` 升至 `6/10` 后因无工具非目标题翻转被拒），两批源码快照与开销记录分别封存。在本目录运行 `python -B audit_autonomous_rsi.py` 可断网零调用复核 `v1/v2` 散列、双开销记录及沙箱函数独立重放。

原准入内的[版本继承与重置对照](CONTINUATION_RESET100_RESULTS.md)在通过独立执行框架熔断保护机制复核及明确恢复后运行25/100次：前24成功，第25连接超时，熔断保护机制停止且未重试。两支开发提案有效，但父子原开发验证准入均2/2，无严格增益、均未接受；评价只完成1/32位置，不能判断后继收益。STOP保持，剩余额度不自动续跑。[原实施协议](CONTINUATION_RESET100_PROTOCOL.md)及[此前准备记录](CONTINUATION_RESET100_READINESS.md)保持研究身份可追溯。

后续[不收费连接诊断](CONNECTION_DIAGNOSTIC.md)的3轮DNS/TLS/公开根路径HEAD均通过，但[独立64次评价新波](LOCKED_CHECKPOINT64_RESULTS.md)在明确恢复后第5请求再次连接超时，熔断保护机制停止。前4请求完成2/32位置，候选仍无完整交付产物，不能估计后继增量。两次重复评测共占30请求、2项失败用量未知，旧25与新5以及两个STOP分别保留；不拼成绩、不重提案、不改准入、不自动继续。

新增[原准入与真实版本继承离线准备](GATE_REPLAY_READINESS.md)，仅标准库、0模型调用。原判定与三份冻结源码的49,152种组合等价，8条历史决定及4条后续加载核验通过；四源双重复仅是隔离影子函数，没有启用待决定规则。本轮重读DGM/STOP/HGM原文，说明原规则与非贪心/元效用路线的边界。

最新[方向信息受控诊断](DIRECTION_PROBE_RESULTS.md)使用48/50次，余2未用。12人工fixture明确披露，非模型基线；保守反馈5/24、方向后继7/24，修复0/12与1/12，正确保持5/12与6/12。绝对保持性仍差，唯一修复未跨重复保持。按事前规则停止同类提示小批，不升级默认循环，[返回RSI主问题的条件](RSI_RETURN_CRITERIA.md)已归档。

最新[共享草稿反馈对照](FEEDBACK_COMPARE_RESULTS.md)使用50/50次，10独立新源、每源一草稿及旧/新各两final。旧15/20、新12/20，修复7/12与4/12，均无正确样本发生退化；差异在两近阈值源。没有接受或持久更新，不支持替换默认反馈。[方向信息后继](FEEDBACK_DIRECTION.md)仅为据此准备的离线候选，未追加调用。

已完成[容差感知反馈候选](FEEDBACK_CANDIDATE.md)：独立入口、不自动改件，区分阈值歧义、确定矛盾和可选见证。753个合格边界报告及80个历史阶段的离线检查通过，未接入正式运行，模型调用0次。研究者候选不计为agent自改进。

新增[反馈进入最终交付产物后的边界诊断](FEEDBACK_BOUNDARY.md)使用零模型调用，重放improver100全部40组草稿和最终请求。10份错误样本获得修复、1份正确样本发生退化；最终15份失败中14份仍有内部信号。另存的确定性判断后处理副本可修正8份，但属于研究者事后对照，未改原成绩、策略或部署。

[下一阶段研究取舍](NEXT_RESEARCH_DECISION.md)已综合任务收益、接受可靠性及改进指令诊断。建议先闭合现有论文证据；四源双重复准入试点已写出94次常规调用、100次硬上限的具体方案，因涉及新准入依据而保持待决定。此轮新增调用0次。[完整批次边界索引](EVIDENCE_SCOPE.md)保留早期验收连续版本继承及遗忘，未以近期task实验替代全部历史。

最新[归档改进指令固定目标诊断](IMPROVER_RESULTS.md)使用84/100次。两份经验的user提示相同，仅提案system改进指令不同；固定目标5/8，流量经验下早期／后期后继7/8与2/8，称重经验下5/8与6/8。方向相反，未支持后期指令稳定优于早期；所有后继保持诊断身份，没有新部署或正式准入口径变化。

最新[固定目标五组准入复测](GATE_REPEAT_RESULTS.md)使用40/50次请求。固定历史接受父子及原两门槛，五组均父子2/2，保持条件成立但严格增益不成立，重建接受0/5。历史接受单列保留，该条件观察不解释为总体假阳性接受（误接受）率。门槛饱和边界及复测已补入第4章正文。

最新[准入饱和核验](GATE_CAPACITY.md)使用零模型调用，逐项核对八次开发决定。三次父版本次已2/2，在严格新增完整交付条件下任何候选均无法被接受；该条件性结果不表示父版在任务分布上完美。缺失交付产物、字段取舍及真实接受分别记录，不将描述清单解释为假阳性接受（误接受）率。

最新[两条轨迹全候选评价](TRAJECTORIES_RESULTS.md)使用84/100次（开发一份响应缺失保留失败）。A2获开发接受，但独立2/4低于父版3/4；拒绝候选A1、B1、B2为3/4、2/4、3/4。四源单次结果仅提供接受可靠性案例。[第4章正文来源](../graduation-thesis-materials/graduation-manuscript/CHAPTER4_SOURCES.md)已同步当前机制及两次重复评测20源评价。

当前[RSI机制证据整合](RSI_SYNTHESIS.md)已完成零模型调用审计。近期父子仅修改task，验证了一次真实接受与下一轮版本继承；两次重复评测独立净差反转，稳定任务收益和改进能力增强均尚未获支持。下一机制缺口是接受可靠性与独立学习轨迹，已暴露20源的身份见[登记](evidence/research-synthesis-20261122/evaluation-exposure.json)。

最新[全量重复推理评价](REPEAT_RESULTS.md)使用80/100次。相同20源、相同版本及初次请求下，父版／后继从第一波16/20、17/20变为第二波14/20、13/20；两次重复评测合计各30/40源次，父版4源、后继6源状态翻转。当前不支持稳定持久策略收益。[论文证据适用范围](EVIDENCE_SCOPE.md)已更新，原始两次重复评测评分分别保留。

最新[20独立源扩展评价](EXPANDED_RESULTS.md)使用80/100次请求，仅比较冻结v3父版与已接受后继。父版16/20、后继17/20，配对新增成功3源、丢失2源；称重均9/10、流量7/10与8/10。单条学习轨迹及每源每臂单次运行不足以证明稳定增益，未据测试结果更新策略。[独立评分](evidence/expanded100-20261122/independent-grades.json) · [逐源配对](evidence/expanded100-20261122/paired-sources.csv)。

最新[字段类型和一致性反馈批次](CONSISTENT_RESULTS.md)使用46/50次。正常入口回归通过，第一轮task更新在开发验证准入由1/2提升到2/2并被接受，第二轮版本继承后候选退化而拒绝。独立完整交付为旧循环3/4、新循环父版4/4、版本继承策略4/4，未观察到同循环下持久策略的额外收益。[独立评分](evidence/consistent50-20261122/independent-grades.json)。

最新[输出契约修复后的两阶段批次](LOOPFIX_RESULTS.md)使用42/50次。全部12份最终响应可解析，独立完整交付为单阶段1/4、固定两阶段1/4、两轮后两阶段2/4。两轮提案均拒绝，后两个检查点策略完全相同，差异不计为自改进收益。fixed另有一份evidence类型不合规。[独立评分](evidence/loopfix50-20261122/independent-grades.json)。

最新[两阶段执行与两轮版本继承实验](LOOP_RESULTS.md)累计使用46/50次。主批42次中两轮提案均拒绝，独立完整交付单阶段1/4、两阶段两个检查点均0/4；两阶段最终响应均因说明文字而无法按严格JSON解析。追加4次仅验证研究者格式修复，在两个已暴露开发输入上交付2/2，尚无新独立验证或递归收益。[独立评分](evidence/loop50-20261122/independent-grades.json)。

[执行时序审计](EXECUTION_BOUNDARY.md)核对了delivery50全部20份请求与独立判断标签。8份水量正确但判断错误，其中6份在执行框架解析数值表达式后仍保留错误字面量判断。新增两阶段计算反馈入口已通过开发记录离线回放，新增模型调用为零，实际收益待新协议检验。

最新完成[面向完整交付的任务指令实验](DELIVERY_RESULTS.md)，使用40/50次请求，其中1次共享开发响应缺失。联合称重与流量反馈候选的水量字段正确3/4、4/4，但完整交付仅0/4、1/4；单一反馈候选均0/4。所有候选开发验证准入未通过，部署均保留父版。[独立评分](evidence/delivery50-20261122/independent-grades.json)。

最新完成[提案契约修复比较](CONTRACT_RESULTS.md)，独立批次使用 40/50 次请求。修复契约候选通过独立行序辨别及称重保持 2/2，原契约候选 0/2；两修复候选仍未通过单位支持，全部检查点完整交付均 0/4，部署均保留父版。修复候选各经历一次接口恢复，归因限于该完整流程。[独立评分](evidence/contract50-20261122/independent-grades.json)。

连续零收益的[机制分析](MECHANISM_ANALYSIS.md)确认提案契约冲突、验收规则与任务执行路径的分离，并用已暴露开发例验证排序和单位换算两项修复均可在现有规则语言中表达。运行 `python -B mechanism_probe.py` 重建零模型调用的研究者对照及一致提案提示样例。

最新完成批次为等量行序变换反馈比较，使用 38/50 次请求。两个匹配区组中常规反馈与变换反馈的独立主要终点均为 0/2，四个候选均保留父版部署。五个检查点在仅换行序及仅换单位的合法正例上均误拒，完整交付各 0/4。[本批结果](ORDER_RESULTS.md) · [独立评分](evidence/order50-20261122/independent-grades.json)。

最新批次为 2026-11-22 的旧称重案例回放比较，独立开销记录使用 49/50 次调用。开发阶段仅 R2 通过联合门槛，独立评分中原反馈与回放组联合成功各为 0/2。R2 保住称重，但误拒全部三份正确流量件。在本目录运行 `python -B report_replay50.py` 可离线核对封存交付产物、资格分母和已暴露开发输入的行序回放。[完整报告](REPLAY_RESULTS.md) · [维护侧独立评分](evidence/replay50-20261122/independent-grades.json) · [研究侧资格逐项表](evidence/replay50-20261122/qualification-pairs.csv) · [实际交付产物逐项表](evidence/replay50-20261122/task-pairs.csv)

2026-11-22 新增 80 次预算批次已结案，实用 75 次（含 3 次恢复），旧 120 次开销记录单列。两条轨迹各完成三轮，轨迹 B 连续接受两个后继。12 道留出题的完整交付为基线 4/12、A 6/12、B 4/12，三组对照最终任务提示相同，所学源记录检查均未在留出输入上触发。[完整报告](PAIRED80_RESULTS.md) · [论文用图](evidence/paired80-20261122/paired-outcomes.pdf) · [维护侧逐条评分](evidence/paired80-20261122/independent-grades.json)。

研究侧按[候选位派发与评分交接说明](benchmarks/paired_holdout_20261122/README.md)锁定版本、派发 12 个候选位、封存 36 条结果并交由独立维护侧评分。[冻结评分接口](benchmarks/paired_holdout_20261122/SCORING_INTERFACE.json) · [运行协议](PAIRED80_PROTOCOL.md)。在本目录运行 `python -B paired80_audit.py report evidence/paired80-20261122/independent-grades.json` 可离线重放开发决定并核对封存原件与独立成绩，`python plot_paired80.py` 重建图件。

[源记录提案开发接口](SOURCE_RULES_DEV.md)提供零模型调用的预检、可执行示例、历史失败回归及下一批 60/80 次预算选项。开发版入口为 `python source_rules_dev.py guide`，完整离线回归为 `python regress_source_rules_dev.py`。

2026-11-22 已完成[同交付产物异源记录诊断](SOURCE_RESULTS.md)。父子同获只读原始记录，剩余两次模型请求用于一次提案和一次开发反馈修订，累计 120/120。运行 `python audit_source_trial.py` 可离线复核可见输入、冻结决定、官方盲评和本地阳性对照。

清水验收单轮实验已在 118/120 次累计尝试内完成。见[父子验证和独立盲评结果](QUAL_RESULTS.md)。在本目录运行 `python audit_qual_round.py` 可断网复核已冻结开发交付产物、版本决定与独立资格评分。真实运行入口为 `python qual_round.py freeze` 和 `python qual_round.py run`，用于具有相同前序开销记录及空批次目录的独立副本。

v1.0.0 开发分区第二阶段已完成 12 题基线和三轮提案。[逐题调用与结果](PACK_DEV_RESULTS.md) · [独立协议](PACK_DEV_PROTOCOL.md)。运行 `python report_pack_dev.py` 可离线重放主批和单列缺件补测，使用官方 grade 复核全部交付产物并重建报告。新副本运行入口依次为 `python pack_dev_stage.py freeze` 和 `python pack_dev_stage.py run`；原始补测仅适用于协议记录的缺件条件。

前序阶段见[两条独立轨迹、诊断续跑与跨族盲评](ENGINEERING_RESULTS.md)、[冻结主协议](ENGINEERING_PROTOCOL.md)和[可复核证据](evidence/engineering-20261121/)。本阶段 12 个留出实例共生成 48 份单独交付产物。固定基线和各轨迹最终使用相同策略，完整交付为 7/12、8/12、7/12、7/12。

### 复核与复跑

在本目录运行 `python audit_engineering.py` 可断网重算开发参考值、核对版本与请求记录，并经题包的公开 CLI 重评全部封存交付产物。`python report_engineering.py` 重新生成报告、逐题 CSV、PNG 和 PDF。数值与出图依赖 NumPy、SciPy 和 Matplotlib。

完整复跑使用独立工作区副本，保留前序证据、题包及工作区私有模型配置，使用空的 `evidence/engineering-20261121` 输出位置。按下列顺序执行，模型运行会产生新的调用成本；网络和模型均可能导致轨迹变化。主实验所用平台源码在证据目录的 `source/`，公开包与盲评代码以 `blind/plan.json` 中的散列绑定，诊断协议另存于 `supplement/protocol.json`。

1. 运行 `python engineering_study.py freeze` 和 `python engineering_blind.py freeze` 固定开发和留出输入，再运行 `python engineering_study.py develop`。
2. 主轨迹部署锁定后，运行 `python engineering_followon.py freeze` 和 `python engineering_followon.py develop`，单独记录诊断续跑。
3. 运行 `python engineering_blind.py run` 及 `python engineering_followon.py final`，封存全部交付产物。随后运行 `python engineering_blind.py grade`、`python engineering_followon.py grade`，最后运行离线复核与报告生成程序。

2026-11-21 工程文件批次从已接受的改进指令版本继承，实跑两轮提案和六题配对评价。[逐题结果](FLOW_RESULTS.md) · [冻结规则](FLOW_PROTOCOL.md) · [证据](evidence/flow-20261121/)。本目录运行 `python audit_flow_round.py` 可离线复核。重建批次请在独立副本使用空的 `evidence/flow-20261121/`，依次运行 `python make_flow_exports.py`、`python flow_reference.py` 和 `node flow-round.mjs`；最后一步消耗真实模型调用。

[清水交付产物设计与文献页码](WATER_DESIGN.md) · [结果与限制](WATER_RESULTS.md) · [原始会话、逐项判分及冻结源码](evidence/water/)

在本目录运行 `python audit_water.py` 可断网复核交付产物、版本加载、接受条件与成本。每个批次的 `source/` 是协议散列对应的源码。真实推理使用项目本地 Pi 与工作区私有 XCM 配置，发送合成清水数据。首批命令为 `node water-study.mjs pilot` 和 `node water-study.mjs formal`，每次运行创建新记录并消耗模型调用。复现历史批次时在独立副本中将该批次快照恢复到项目根目录并恢复锁定依赖。追加批次入口为 `node water-followup.mjs`，须在独立副本运行，已有追加批次记录时程序会停止，以保留原始证据。离线探针与研究者修改均不计入实验收益。

## 本地离线验证

已在 Windows、Node.js 24.14.0、Pi 1.5.2 上验证。以下命令均在本目录运行。

```powershell
.\node_modules\.bin\pi.cmd --version
npm.cmd run probe
```

在干净副本恢复依赖可运行 `npm.cmd ci --ignore-scripts --no-audit --no-fund`。项目使用本地安装和 npm 锁文件。

[验证程序](probe.mjs)以 Pi SDK 启动三个独立的内存会话，显式指定系统提示、资源加载器、设置和工具集合。首次使用 v0，第二次选定夹具 v1，第三次继续选择 v1。每轮核对有效系统提示、上下文标记、空历史和空工具列表，并校验三个会话的标识各异。每次运行的有效提示、夹具散列和会话标识保存在 `.runs/probe-*/result.json`。

此处的版本选择由测试程序指定。验证范围是启动时加载的内容，进程文件访问边界、模型实际收到的请求、真实候选接受与 RSI 收益均须另行验证。运行该程序无需模型凭据或求解器。
