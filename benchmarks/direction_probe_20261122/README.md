# 方向信息受控诊断包

2026-11-22。12独立新来源，称重/流量各6；每族错误decision与容差内正确decision各3。两条件的报告方向在全包各自above/below各3，amount均通过原1e-8容差，evidence正确，无见证，全部触发ambiguous。Fraction/Decimal/binary64及历史物理信号去重检查已完成；标签与参考在custodian/sealed.dpapi，不派发。

公开输入已在实现锁后释放至evidence/direction-probe50-20261122/public/{tasks,drafts}.json。每源同一人工草稿，base和direction各两次final，共48请求；独立硬预算50，剩2次不用，不重试。维护侧对12份真实fixture运行48槽Mock，核对奇偶顺序、相同重复user、固定task、人工输入身份声明、实际反馈内容、输入长度和第49请求阻断。空响应保留完整分母。实现及政策锁见该批plan.json；handoff.json与preflight-review.json绑定输入和事前审查。

人工草稿6/12正确是构造条件，不是agent基线，不与前批自然草稿合并。最终按两个条件分别报告修复和保持/破坏，按家族、报告方向和12来源配对重复分报；48最终位置不等于48独立来源。只比较反馈及提示整体处理，无版本接受、持久更新或RSI收益主张。按冻结协议，本批后停止同类反馈提示小批。

READY.json中的public_dispatched=false是构造时快照；实际派发状态以本批handoff.json为准。维护侧零模型、零节点调用。模型结果封存后才解封来源级标签用于独立评分。
