# 承接／重置批次独立审计：连接超时中止

2026-11-22。已完成实际归档的独立审计，但实验未完成。北京时间20:56:17，第25次请求 T01-reset-parent-draft 返回 stop=error、UND_ERR_CONNECT_TIMEOUT、httpStatus=null、calls=1，守卫写入持久STOP，未继续派发。RUNNING.lock已释放，未生成results-seal.json，未重试、补跑或返还预算。独立审计自身无模型、Node、SSH、集群或求解调用。

## 已执行内容与身份

原plan及其全部绑定、新守卫manifest与恢复记录均匹配。对全部25项请求逐字核对 request 和实际 sent 的system/user、模型、1200输出上限、temperature=0和关闭thinking；任务来自冻结题包，政策来自对应父代或候选。两支提案提示分别包含自己的实际开发结果。独立标准库表达式复算与归档两阶段反馈、交付字段一致，未导入NumPy或研究执行运行时。

两支均提出有效task改写，其他政策字段不变。独立重算原两题门槛：两支父代和候选各2/2，retain=true、gain=false，故accepted=false，next_policy均保留对应父代。没有发生新的接受后版本部署。四检查点versions身份与实际已发请求一致；未发送的检查点不能据此称为已加载或已评价。

## 完整分母与覆盖

原计划为8个来源、4个检查点，共32个评价位置：完成1、尝试失败1、未运行30。唯一完成位置为T01/carry-parent，amount、decision、evidence均正确。T01/reset-parent在草稿请求连接阶段失败，没有最终交件；T02至T08全部未派发。

| 检查点 | 完成交件 | 尝试失败 | 未运行 | 全分母成功记账 |
|---|---:|---:|---:|---:|
| carry-parent | 1 | 0 | 7 | 1/8 |
| reset-parent | 0 | 1 | 7 | 0/8 |
| carry-candidate | 0 | 0 | 8 | 0/8 |
| reset-candidate | 0 | 0 | 8 | 0/8 |

这些比例仅为中止批次的完整分母交付记账，不是四版本能力比较。每个来源均缺少完整父代／候选配对，逐源增量与差值之差全部不可估计，记录为null，不以未运行位置的零交付推导负收益。32个位置也不是32个独立来源。

## 请求成本与停止证据

25个唯一请求槽位对应25个唯一会话，每次桥记录calls=1。前24个成功响应报告input=16,077、output=1,677、cacheRead/cacheWrite=0，共17,754 token；响应耗时合计73,004毫秒。第25项响应虽报告usage零，但连接超时没有可核对的结算证据，单列1项未知用量，不解释为免费或退还额度。当前已占用25个槽位，剩余额度不自动续跑。

89条监测样本含37条后台样本；25次请求前后均有对应采样，顺序与实际请求完全一致。后台相邻最大间隔2.015456秒，最低可用物理47.97185 GiB、提交余量53.00152 GiB，均高于16 GiB操作阈值。Node stderr为空。此次已记录停止原因是连接超时，不是已观察到的内存分配错误；这些结果仍不能证明此前OOM根因消除。STOP后未观察到新的派发。

## 暴露与交付

新增 independent-runtime-exposure.json 单独登记D01两支开发、原G01/G02复用、T01已派发；失败传输也保守记为暴露。T02至T08未派发。原冻结provenance未改，不声称八个新源均已模型评价。

复现入口 independent_stopped_audit.py；逐位置及成本记录 independent-stopped-results.json；实际请求、事件和停止证据哈希见 independent-stopped-lock.json。该锁是中止证据锁，不冒充正常完成封存。结论仅为停止守卫实际拦截及未完成实验审计，不提供承接优于重置、改进器收益或RSI收益证据。
