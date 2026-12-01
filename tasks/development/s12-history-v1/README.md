# S12 最小开发任务：采样压力时程分析

2026-11-17。任务标识`s12-history-v1`，来源族`VanDorsselaer2018-TNT-freefield`，仅开发使用，不是未见测试。源为获批历史作业8941511的13路压力时程；没有复制第3章agent轨迹、技能、角色或原始参考评分。

- **模型侧仅挂载 [agent/](agent/)**：`task.json`和13个压力数据文件，共14个文件；要求按公开定义输出各测点采样数、时间范围、窗口覆盖和采样峰值超压/时刻。没有名义MAPE、发表参考读数、人工结论、验收标签或参考答案。
- **研究侧 [research/contract.json](research/contract.json)**：由Decimal独立归约原始数据生成的分析验收值、容差、来源族与输入哈希；不是物理真值或正式Gold。禁止把本任务父目录整体挂载给模型。
- **[research/provenance.json](research/provenance.json)**：原件路径及哈希。原件未修改；输入文件是为隔离执行创建的逐字节副本，非第二套仿真结果权威入口。
