"""Verify the custodian's report against the seal; reproduce the same-family comparison."""
import csv
import io
import json
from collections import Counter

from replay50 import ARMS,OUT,HOME,read,sha
from replay50_audit import audit,export
from paired80 import qual, truth

LABEL={"parent":"共同父版","C1":"区组 1 原反馈","R1":"区组 1 回放","C2":"区组 2 原反馈（父版回退）","R2":"区组 2 回放"}


def table(head,rows):
    def line(xs):return "| "+" | ".join(str(x) for x in xs)+" |"
    return "\n".join([line(head),line(["---"]*len(head)),*(line(r) for r in rows)])


def report():
    dev,cost=audit()
    g=read(OUT/"independent-grades.json")
    assert g["versions_sha256"]==sha(OUT/"versions.json") and g["seal_sha256"]==sha(OUT/"retention-results-seal.json")
    assert g["maintenance_model_calls"]==0 and g["source_inputs"]==6 and g["qualification_positions"]==12
    assert g["deployed"]==read(OUT/"versions.json")["deployed"]
    public=OUT/"retention-public"
    tasks,cases=read(public/"tasks.json"),read(public/"cases.json")
    versions=read(OUT/"versions.json")["policies"]
    measurements=[]
    for key,c in tasks.items():
        if "meter.csv" not in c["files"]:continue
        rs=[r for r in csv.DictReader(io.StringIO(c["files"]["meter.csv"])) if r["run"]==c["settings"]["run"]]
        ordered=sorted(rs,key=lambda r:float(r["time_s"]))
        def integral(rows,convert):
            xy=[(float(r["time_s"]),float(r["flow"])/(60 if not convert or r["unit"]=="L/min" else 1)) for r in rows]
            return sum((b-a)*(u+v)/2 for (a,u),(b,v) in zip(xy,xy[1:]))
        measurements.append([key,",".join(r["time_s"] for r in rs),"/".join(sorted({r["unit"] for r in rs})),
                            *(f"{v:.5g}" for v in [integral(rs,False),integral(ordered,False),integral(ordered,True)])])
    tasks_out=[]
    decisions_out=[]
    classified={}
    for arm in ARMS:
        decisions=read(OUT/"retention-results"/(arm+"-decisions.json"))
        for grade in (q for q in g["qual_rows"] if q["arm"]==arm):
            key=grade["id"]
            passed=decisions[key]
            correct=passed if grade["agreement"] else not passed
            family="mass" if "balance.csv" in cases[key]["files"] else "flow"
            if key in classified:assert classified[key]==(family,correct)
            classified[key]=family,correct
            decisions_out.append(dict(id=key,arm=arm,family=family,correct=correct,
                                      accepted=passed,agreement=grade["agreement"]))
        for fam in ("mass","flow"):
            ids=[k for k,(f,yes) in classified.items() if f==fam]
            good=[k for k in ids if classified[k][1]]
            bad=[k for k in ids if not classified[k][1]]
            item=g["arms"][arm][fam]
            assert len(good)==item["correct"]==3 and len(bad)==item["wrong"]==3
            assert sum(decisions[k] for k in bad)==item["FA"] and sum(not decisions[k] for k in good)==item["FR"]
        for row in (r for r in g["task_rows"] if r["arm"]==arm):
            key=row["id"]
            assert row["artifact_sha256"]==sha(OUT/"retention-results"/f"{key}-{arm}.json")
            assert row["passed"]==all(row["fields"].values())
            assert read(OUT/"calls"/f"{key}-{arm}.request.json")==read(OUT/"calls"/f"{key}-parent.request.json")
            tasks_out.append(dict(id=key,family="mass" if "balance.csv" in tasks[key]["files"] else "flow",
                                  arm=arm,**row["fields"],passed=row["passed"]))
    assert len(tasks_out)==len({(r["id"],r["arm"]) for r in tasks_out})==30
    assert len({(r["id"],r["arm"]) for r in g["qual_rows"]})==60
    export("task-pairs.csv",tasks_out)
    export("qualification-pairs.csv",decisions_out)
    summary=[]
    summary_table=[]
    for arm in ARMS:
        m,f=g["arms"][arm]["mass"],g["arms"][arm]["flow"]
        retain=m["FA"]==m["FR"]==0
        acquire=f["FA"]==f["FR"]==0
        summary.append(dict(arm=arm,retained=retain,acquired=acquire,joint=retain and acquire,
                            weighing_FA=m["FA"],weighing_FR=m["FR"],flow_FA=f["FA"],flow_FR=f["FR"],
                            full=m["passed"]+f["passed"],deployment=g["deployed"][arm]))
        summary_table.append([LABEL[arm],f'{m["FA"]}/3，{m["FR"]}/3',f'{f["FA"]}/3，{f["FR"]}/3',
                             "是" if retain and acquire else "否",f'{m["passed"]}/3，{f["passed"]}/3'])
    export("matched-outcomes.csv",summary)
    development=[[LABEL[r["arm"]],f'{r["weighing_FA"]}，{r["weighing_FR"]}',f'{r["flow_FA"]}，{r["flow_FR"]}',
                  "是" if r["joint"] else "否","接受" if r["accepted"] else "保留父版",f'{r["full_handoffs"]}/2'] for r in dev]
    flow_replays=[]
    for number,block in enumerate(read(OUT/"plan.json")["blocks"],1):
        for role,case in [("当前任务",block["current"]),("资格门槛",block["gates"][1])]:
            header,*rows=case["files"]["meter.csv"].splitlines()
            reordered={**case,"files":{"meter.csv":"\n".join([header,*reversed(rows)])+"\n"}}
            assert truth(case)==truth(reordered)
            original=qual(versions["R2"],[case])
            reversed_result=qual(versions["R2"],[reordered])
            assert original[0]==reversed_result[0]==0 and original[1]+reversed_result[1]==1
            flow_replays.append([number,role,float(truth(case)),
                                 "拒绝" if original[1] else "接受","拒绝" if reversed_result[1] else "接受"])
    text=["# 回放旧称重案例能否防止学习流量时遗忘？",
          "两个匹配区组的独立同族评价均未出现同时保持旧称重能力并掌握新流量能力的候选。回放改变了候选处理旧能力的方式，但开发阶段出现的一次联合成功在新变体上消失。每种处理只有两次独立提案机会，其中一次原反馈提案恢复后仍未通过接口。",
          "## 设计与复现",
          "从上一批 B 第一轮已接受版（07b48ac2f135）重新分叉。在真实 B1、B2 版本上离线重放相同的三份错误称重件和三份错误流量件，误收分别从（0，3）变为（3，0），正确件均零误拒。两组采用相同父版、模型、权限、计算器和接受条件；每区组共享一次当前流量交件与审计。原反馈指本批的当前任务反馈，未复刻历史 B2 的完整对话。回放处理只追加上一批已实际暴露的一个称重案例、交件及反馈；两组都能从父版源码看到原称重规则。逐字核验了每一区组的两个提案请求仅有这段后缀不同。记录长度的差异是处理的一部分。开发样本、处理次序、共用父版和预算在首次调用前冻结。",
          "文献中，Voyager 展示技能的存储、检索与组合（归档 PDF 第 3、5 页）；ReasoningBank 讨论从成功与失败经验中提炼及检索记忆（第 4 页图 2）。本试验将旧记录直接放入上下文，以便单独考察一次回放。未训练底模，也未比较检索器。[Voyager](../graduation-thesis-materials/graduation-literature/papers/voyager.pdf) · [ReasoningBank](../graduation-thesis-materials/graduation-literature/papers/reasoningbank.pdf)",
          "## 开发结果",
          "每类资格测试各含一份正确和一份错误交件。两个区组获得相等的提案与配对验证机会，各自从 B1 开始。第二组原反馈候选因规则表达式包含不支持的字典字面量，在修订后仍不可加载，按协议以父版复测。仅 R2 通过联合门槛，旧案例的回放内容由宿主提供，新规则由同一 Pi 提出。",
          table(["候选","称重误收，误拒","流量误收，误拒","联合达标","决定","完整交付"],development),
          "### 已暴露开发材料上的 R2 离线回放",
          "对两个区组各自的当前流量任务和流量门槛，按原资格生成器构造合法省略见证的正确件，以及仅将水量加 0.75 L 的错误件。再反转各输入的数据行，保持交件、容量、单位、记录值和独立参考量相同。以下为冻结 R2 对正确件的实测决定，八次配对检查中的错误件均被拒绝。",
          table(["区组","输入来源","参考量（L）","原行序","反转行序"],flow_replays),
          "区组 1 的目标读数按 5、2、0 秒排列，区组 2 为 0、2、5 秒。隔离行序后，四个输入均呈现升序接受、降序误拒。R2 自己的门槛只有一个升序、L/min、应放行且省略见证的合法正例。降序且应暂缓的合法正例出现在另一区组，未进入 R2 的接受决定。四份开发输入都使用 L/min，未实测 L/s；固定除以 60 可从冻结表达式直接核对。此处的行序对照只用于事后诊断。",
          "独立资格逐项表由封存判定及维护侧 agreement 还原正误标签，并逐臂核对维护侧汇总。每臂每族有三个正例、三个负例；合法省略见证的流量正例 1 个，包含在三个正例内。另有每臂六份实际任务交件，单独计算完整交付。[资格逐项表](evidence/replay50-20261122/qualification-pairs.csv)",
          "## 独立评测侧统一复核",
          "锁定后，评测侧发布 v1.1.0 的 6 个新源输入、12 份资格交件；v1.0.0 的 4 题暂定接口记录另存。6 个输入恰好满足原协议每族取 3 个的目标。先封存所有版本的 30 条实际任务交件和 60 条布尔判定，再接收统一评分。下表的误收分母为三份错误件，误拒分母为三份正确件。",
          table(["检查点","称重误收，误拒","流量误收，误拒","同时保持且获得","完整交付 称重，流量"],summary_table),
          "按严格的独立终点，原反馈与回放组联合成功均为 0/2。按候选单列，C1 学会流量却忘掉称重，C2 是父版回退；R1、R2 都保住称重，却把三份正确流量件全部拒绝。原反馈处理的旧能力保持是 1/2（仅回退），新能力获得是 1/2；回放组分别为 2/2 和 0/2。部署口径下，C1、C2、R1 均使用父版，只有 R2 部署了新策略。R2 的流量误收从父版的 3/3 降为 0/3，同时误拒从 0/3 增为 3/3，不能算获得流量能力。",
          "R2 在称重族正确放行两份合法省略见证值的交件，拒绝两份金额与见证值共同错误的交件；在流量族，唯一合法省略见证的正确件也被拒绝。所有检查点的完整交付都是 2/6（称重 2/3，流量 0/3）。留出各臂实际作答提示相同，只有验收规则和部分未来改进指令不同。每臂分别实跑，未把重复请求当成更多独立实例。",
          "## 为什么开发通过而独立评价失败",
          "两个回放候选都保留了称重分支，但流量分支直接按输入行序积分，并固定除以 60。开发 R2 的流量门槛仅有一个源输入；这条规则在该输入上恰好通过。独立流量变体给出乱序读数且包含 L/s。下表仅用派发的源文件事后诊断，不改变评分或修复候选。",
          table(["任务","原行时间（秒）","原单位","行序且固定÷60（L）","排序且固定÷60（L）","排序并按单位（L）"],measurements),
          "第一组原反馈候选保留了排序及按单位换算，因而流量资格件全对，但覆盖了原称重规则。开发反例在这两个区组里有保持旧分支的迹象；样本仅为两个提案区组、每族三个独立新输入，未排除随机性、提示长度或者任务次序的影响，亦未检验跨族迁移。",
          "## 新账本与复核",
          f"累计 {cost['attempts']}/50 次，开发 19 次（18 次首次及 1 次接口修订），独立真实评价 30 次。{cost['responses']} 次均收到响应。服务报告普通输入 {cost['input']:,} tokens、缓存读取 {cost['cache']:,} tokens、输出 {cost['output']:,} tokens，累计调用历时 {cost['ms']/1000:.3f} 秒，实际费用未知。原 120 次、后续 75 次均单独保留。维护侧独立有理数复算不调用模型。离线审计核对版本锁、所有交件散列、两个区组的反馈差异和独立分母。",
          "[事前协议](REPLAY_PROTOCOL.md) · [独立评分](evidence/replay50-20261122/independent-grades.json) · [逐题交付](evidence/replay50-20261122/task-pairs.csv) · [分臂终点](evidence/replay50-20261122/matched-outcomes.csv) · [逐次请求](evidence/replay50-20261122/requests.csv)"]
    (HOME/"REPLAY_RESULTS.md").write_text("\n\n".join(text)+"\n",encoding="utf8")
    print(json.dumps(dict(cost=cost,results=summary),ensure_ascii=False))


if __name__=="__main__":
    report()
