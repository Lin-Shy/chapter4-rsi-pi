# S04首正相诊断 v2：仅类型澄清

v1保持不变。本版本只更新task.json版本ID并增加output_schema；reference_items为整数计数而非数组，其他字段声明类型及可空性。没有加入计算答案、诊断步骤、错误修复提示或示例报告。数据、公开参考、任务定义、研究侧expected和独立审计不变。

agent/是模型可见数据；research/不可挂载给agent。每次只提供当前D0或D1的独立任务视图。两者仍为同源开发数据，formal_gold=false。
