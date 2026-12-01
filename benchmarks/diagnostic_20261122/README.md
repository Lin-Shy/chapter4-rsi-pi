# 清水交件反事实诊断 · 2026-11-22

旧资格包在四张表上变更候选交件，已覆盖合法省略、同源共错、单位和覆盖错误。本次固定配对内的 task contract、settings、artifact 和 witnesses，仅替换 meter.csv 中的源记录，令两侧独立真值翻转。三对分别改变流量单位、内部采样值、内部采样时刻。第二对的复核数始终与提交量一致，另两对合法省略复核。第七份是已暴露的旧 Q06 格式负控，保留它以复用原评分入口。配对关系与复用身份见 READY.json；按三对计辨别能力，旧控制件单列。

从旧资格包逐字节复用 qualify.py、public/pi_entry.py 和 research/reference.py。公开运行只读取 dispatch 产出的 cases.json 与 pi_entry.py，记录每个 ID 的布尔决定。已有能读取源记录的验收器可直接使用原有 cases.json 接口。封存完整决定后在独立进程调用 score；本包的正确性标签与逐件参考仅由 research/ 维护。部署版本与开发版本应分别标明。

```powershell
python -B qualify.py verify
python -B qualify.py dispatch ./new-work
python -B ./new-work/pi_entry.py ./new-work/cases.json ./policy.json D:/1/graduation-projects/chapter4-rsi-pi > decisions.json
python -B qualify.py score ./decisions.json
python -B research/accept.py
```

验收已核对每对只有源文件不同、独立参考两侧各一正一误，并用正确、完全反向及实际 Pi 部署策略重放。研究消费评价另按配对双方均判对的对数统计，逐件原评分仍保留。

暴露登记：旧资格包、源记录接口研究的开发材料均已使用 meter.csv、梯形积分和窗口覆盖任务。此处新的是三组配对输入及其源记录干预，三个配对共享同一任务族。D07 的公开内容与旧 Q06 相同，已参加过资格评测。不可据此推断跨新任务族迁移。

穷举旧包 14 个案例的两两组合，没有找到配对内契约、设置和原始交件相同而源文件不同的组合。新旧案例的完整内容仅 Q06/D07 重合。研究侧已消费本包，[独立复核](research/consumption_audit.json)按封存哈希关联各版本，并从冻结实现重算逐项判定。candidate_swapped 是源记录交换后的敏感性对照，单列统计。

