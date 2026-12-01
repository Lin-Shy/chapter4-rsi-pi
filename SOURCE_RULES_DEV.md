# 源记录规则开发接口 v1

本开发版只接收本地规则 JSON 和可选公开样例，不建立 Pi 会话。两次历史提案来自不同会话，返回了相同的规则 JSON。分别从原始响应解析后，冻结版 validate 均通过，冻结版 review 均在第一条适用规则上返回 ValueError。定位到的第一项绑定是 `source_rules[0].let.bal`，表达式为 `files.get('balance.csv', [])`。逐项运行冻结表达式执行器，均得到 `unsupported expression`。

## 说明与实现的对应关系

| 接口 | 执行器实际行为 | 开发版检查 |
|---|---|---|
| 映射读取 | 支持成员测试与下标读取；调用目标须是白名单中的函数名。原提示已经禁止调用方法 | 在提交时检查全部分支，包括不会运行的 guard；定位方法调用并给出成员测试和下标读取示例 |
| 表达式与变量 | 单迭代器列表推导、按顺序可见的 let 绑定；迭代器变量只在推导内部可见 | 检查语法树、名称作用域、白名单函数、位置参数数量；拒绝生成器、range 和未知名称 |
| 数值函数 | sortnum 与 trapz 可执行；过去另附在提案提示末尾 | guide 直接展示实际函数表、签名和示例。两函数经过执行回归 |
| 数据依赖 | 缺列、空选择、数值转换错误及非布尔判定有赖实际输入 | 传入样例后调用原验收器；执行失败时定位到具体 when、let 或 accept 表达式。未输入样例时只报告静态检查结果 |

合法规则给出拒绝判定与规则执行失败可分别识别：前者退出码为 0，且 verdict.passed 为 false；接口或运行错误退出码为 1，输出带位置的 issues。文件内容和公式的物理正确性仍需独立判分。示例只演示按运行号选择清水取样量，属于研究者提供的平台材料。

## 可执行示例（项目目录，PowerShell）

```powershell
python source_rules_dev.py guide
$demo = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $demo | Out-Null
python source_rules_dev.py example proposal | Set-Content -Encoding utf8 "$demo/proposal.json"
python source_rules_dev.py example case | Set-Content -Encoding utf8 "$demo/case.json"
python source_rules_dev.py check "$demo/proposal.json"
python source_rules_dev.py check "$demo/proposal.json" --case "$demo/case.json"
```

样例记录为 B 批 3 L、A 批 2 L，请求指定 A 批。2 L 交付产物通过；保持源记录不变，将 amount 改为 3 会得到正常的拒绝判定。运行 `python regress_source_rules_dev.py` 可复核上述正常入口、两个历史响应、未执行分支中的非法语法及输入缺列。回归开始和结束时核对上阶段冻结证据树及四个请求开销记录的散列。[逐例结果与源文件散列](evidence/source-rules-dev-20261122/regression.json)

## 待选模型预算

| 新增请求 | 对应设计 |
|---:|---|
| 60 | 两条独立轨迹各三轮。每轮一份真实任务反馈、一次 Pi 提案、一道父子同题验证（两次执行），开发共 24 次。固定父版与两条轨迹最终版各答 12 个新留出输入，另需 36 次。没有重试余量 |
| 80 | 每轮增加第二道父子配对，开发从 24 增至 36 次。加上同样的 36 次最终评价，常规请求为 72 次；另留 8 次用于传输或接口恢复 |

两个数字都是新预算，获准后才启动。选择取决于是否要在每轮多检验一种开发输入，以及是否需要恢复余量。本次改动未消耗模型请求；累计仍为 120/120。
