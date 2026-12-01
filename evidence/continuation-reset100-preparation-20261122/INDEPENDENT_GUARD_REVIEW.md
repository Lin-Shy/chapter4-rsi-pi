# 恢复守卫独立复核：第二版通过

2026-11-22。已阅读新增包装入口、离线传输替身、恢复附录及实际工程桥。原冻结实验入口不变；新增 run 确实将 GuardedDriver 传给原 execute，GuardedDriver 又调用原 Driver.single。采样责任、2秒间隔、物理和提交余量各16 GiB的事前操作阈值已明确；该阈值不是容量实测结论。

独立注入测试使用真实 GuardedDriver 和继承的 Driver.single，以内存采样替身及进程管道替身替代外部执行。未运行Node、网络、求解或真实内存压力。第二版13项全部通过：正常成功、低内存、采样异常、既有STOP、注入后台停止、响应后低内存、缺响应、hostError、stop=error、allocation failed stderr、写管道MemoryError、VirtualAlloc stderr、transportError。故障测试验证第二次派发被阻断且STOP持久，已尝试槽位保留。后台停止用例注入停止状态，并非真实长时后台负载测试；实际run启动后台线程的连接经源码核对。

初次两项失败及第二版修正：

1. 初版stderr单独含 `VirtualAlloc returned NULL` 时未识别。第二版增加virtualalloc等分配错误关键词，复跑时首个尝试保留、STOP落盘、第二次派发被阻断。
2. 初版响应含非空 `transportError`、但stop不是error时未停止。第二版直接检查非空transportError，复跑通过。此项是防御性不一致响应注入，不声称已经在真实桥中观测到该组合。

当前证据为 independent-guard-injection.json，复现入口 independent_guard_check.py。初次失败报告、测试源码、审查意见及旧manifest/review保留在guard-revision1-rejected。第二版manifest通过supersedes_rejected_manifest_sha256绑定旧身份，独立核验新源码、预检报告、原计划及其绑定文件，均一致。

当前 guard-independent-review.json 的 passed=true，只代表第二版守卫的技术复核通过，不代替协调侧授权或研究执行侧绑定manifest的恢复记录。本意见不代写恢复授权，也未修改研究侧实现。实际启动仍须再次采样，保留2秒监测、每次请求前后检查、持久STOP及100硬上限；只运行这一串行批次。真实Pi离线预检报告证明短时入口加载及替身响应通过，不证明持续负载或OOM根因消除。
