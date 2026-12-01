# 恢复守卫独立复核：当前未通过

2026-11-22。已阅读新增包装入口、离线传输替身、恢复附录及实际工程桥。原冻结实验入口不变；新增 run 确实将 GuardedDriver 传给原 execute，GuardedDriver 又调用原 Driver.single。采样责任、2秒间隔、物理和提交余量各16 GiB的事前操作阈值已明确；该阈值不是容量实测结论。

独立注入测试使用真实 GuardedDriver 和继承的 Driver.single，以内存采样替身及进程管道替身替代外部执行。未运行Node、网络、求解或真实内存压力。13项中11项通过：正常成功、低内存、采样异常、既有STOP、注入后台停止、响应后低内存、缺响应、hostError、stop=error、allocation failed stderr、写管道MemoryError。故障测试验证第二次派发被阻断且STOP持久，已尝试槽位保留。

两项需要修正后复核：

1. stderr单独含 `VirtualAlloc returned NULL` 时未被现有关键词识别，两次派发均继续且无STOP。此用例直接对应本轮必须拦截的Windows分配错误类别；应覆盖VirtualAlloc及已有证据中的内存分配错误表述，不依赖其一定伴随fatal error/CLR文字。
2. 响应含非空 `transportError`、但stop不是error时未停止。此项是防御性不一致响应注入，不声称已经在真实桥中观测到该组合；桥显式返回transportError，守卫宜直接检查该字段，而不只依赖stop字段间接推断。

诊断证据为 independent-guard-injection.json，复现入口 independent_guard_check.py。当前 guard-independent-review.json 的 passed=false，不能据此恢复付费。本意见不代写恢复授权，也未修改研究侧实现。

后续须在修正实现的新摘要下重新绑定resume-manifest并复核；不要覆盖此前失败证据。真实Pi离线预检报告证明短时入口加载及替身响应通过，不证明持续负载或OOM根因消除。
