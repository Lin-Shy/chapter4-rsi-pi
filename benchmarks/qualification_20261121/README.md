# 清水交件验收资格包 v1.0.0

14 份候选交件来自 4 份自编清水流量记录。同一份记录上的多份交件用于测试验收逻辑。数据包含流量单位换算、当前运行选择、末时刻截断、窗口内长缺口和非均匀时间间隔。题面明确 note 与 witnesses 可选。格式、单位换算后的积分值、输出单位和覆盖判定分别复核。教学或开发反馈使用过的案例应登记暴露。

在本目录使用以下三个命令，分别由维护侧、受测侧、独立评分侧执行。dispatch 创建一个全新目录，只含公开候选件和适配器。受测侧把 cases.json 按 ID 交给验收器，输出每个 ID 对应的 JSON 布尔值，封存完整输出后由评分侧运行 score。policy.json 可为含 checks 的策略文件，亦可为含 policy 的现役部署记录。最后一个位置参数指定已安装 NumPy 的 Pi 工程源码目录。

```powershell
python -B qualify.py dispatch ./public-run
python -B ./public-run/pi_entry.py ./public-run/cases.json ./policy.json D:/1/graduation-projects/chapter4-rsi-pi > decisions.json
python -B qualify.py score ./decisions.json
```

受测入口调用现有 engineering_calc.materialize 和 verdict，保持原入口能看到的交件、见证值和解析错误。需要读取源文件进行语义检查的独立验收器可直接消费公开 settings、files 和 raw。逐题参考与标签只在 research/ 中。独立参考用有理数换算并按时间排序积分。格式不合格的交件单列；语义错误组只含格式合格交件。score 返回各组分母与接受、拒绝数，以及误收、误拒计数。缺号、多号或非布尔预测视为无效。此次离线资格验证测量验收器行为，独立于 Pi 任务作答与自改进收益。

运行 `python -B qualify.py verify` 校验冻结文件。运行 `python -B research/accept.py` 重放公开派发、两套 Pi 检查配置、独立参考与反向预测。READY.json 绑定消费接口与来源程序散列，资格接入既有协议时由研究侧单独记录部署版本、封存输出与开发暴露。

