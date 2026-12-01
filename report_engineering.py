"""Generate the chapter's descriptive tables and figure from sealed blind grading."""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib import font_manager

from audit_engineering import audit
from engineering_study import HOME,ROOT,read
from engineering_blind import FINAL
from engineering_followon import EXTRA

LABEL={"base":"固定基线","A":"轨迹 A","B":"轨迹 B","S":"诊断续跑"}
FAMILY={"torque":"紧固件复检","kit":"维修套件齐套","schedule":"调试工序排程"}


def md_table(head,body):
    line=lambda row:"| "+" | ".join(map(str,row))+" |"
    return "\n".join([line(head),line(["---"]*len(head)),*(line(row) for row in body)])


def ratio(n,d):
    return f"{n}/{d}" if d else "0/0（不可估）"


def generate():
    audit_result=audit()
    out=ROOT/"report"
    out.mkdir(exist_ok=True)
    plan=read(FINAL/"plan.json")
    grades={**read(FINAL/"grades.json"),**read(EXTRA/"grades.json")}
    rows=[]
    for task in plan["tasks"]:
        for arm in LABEL:
            label=task["id"]+"-"+arm
            if label not in grades:
                continue
            event=read(ROOT/"events"/(label+".json"))
            grade=grades[label]
            artifact=event["artifact"] if isinstance(event["artifact"],dict) else {}
            amount=artifact.get("amount")
            rows.append(dict(id=task["id"],family=task["family"],arm=arm,policy=event["policy"],
                returned=event["raw"] is not None, amount=amount if type(amount) in (int,float) else None,
                decision=artifact.get("decision"),full=grade["pass"],accepted=event["passed"],
                decision_ok=grade["fields"].get("decision",False),amount_ok=grade["fields"].get("amount",False),
                evidence_ok=grade["fields"].get("evidence",False),expressions=len(event["expressions"]),
                witnesses=len(event["witnesses"]),expression_errors=len(event["errors"])))
    with (out/"paired.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    arms=list(dict.fromkeys(r["arm"] for r in rows))
    fams=list(dict.fromkeys(r["family"] for r in rows))
    by_arm={a:[r for r in rows if r["arm"]==a] for a in arms}
    correct=lambda group:sum(r["full"] for r in group)
    family_table=[]
    for family in fams:
        groups=[[r for r in by_arm[a] if r["family"]==family] for a in arms]
        family_table.append([FAMILY.get(family,family),*[ratio(correct(g),len(g)) for g in groups]])
    summary=[]
    for a,group in by_arm.items():
        wrong=[r for r in group if r["amount"] is not None and not r["amount_ok"]]
        good=[r for r in group if r["full"]]
        incorrect=[r for r in group if not r["full"]]
        summary.append([LABEL[a],sum(r["returned"] for r in group),ratio(len(good),len(group)),
            ratio(sum(r["accepted"] for r in wrong),len(wrong)),ratio(sum(not r["accepted"] for r in good),len(good)),
            ratio(sum(r["accepted"] for r in incorrect),len(incorrect)),sum(r["amount"] is None for r in group)])
    item_order=[task["id"] for task in plan["tasks"]]
    indexed={(r["id"],r["arm"]):r for r in rows}
    paired=[]
    for a in arms[1:]:
        comparisons=[(indexed[name,"base"]["full"],indexed[name,a]["full"]) for name in item_order]
        wins=sum(new and not old for old,new in comparisons)
        losses=sum(old and not new for old,new in comparisons)
        paired.append([LABEL[a],wins,losses,len(comparisons)-wins-losses,f"{100*(wins-losses)/len(comparisons):+.1f}"])
    rounds=[]
    dossiers=sorted((ROOT/"events").glob("*-decision.json"))
    for file in dossiers:
        r=read(file)
        code=file.stem.removesuffix("-decision")
        counts=[]
        for arm in ("parent","child"):
            counts.append(ratio(sum(pair[arm]["success"] for pair in r["paired"]),len(r["paired"])) if r["paired"] else "未验证")
        reasons={"regression":"退化，拒绝","invalid or unavailable proposal":"无可加载提案","unchanged proposal":"同版本，拒绝",
                 "gain with retention":"增益且保持，接受","no qualifying gain":"无合格增益"}
        rounds.append([code,*counts,r["qualification_before"],r["qualification_after"] or "未验证",reasons[r["reason"]]])
    costs=defaultdict(lambda:Counter(n=0,ok=0,retry=0,inp=0,out=0,ms=0,calc=0))
    transport=Counter()
    for file in (ROOT/"calls").glob("*.response.json"):
        s=file.name.split("-")
        row=read(file)
        stage=("封存 "+LABEL[s[2]] if s[0]=="final" else "平台试点" if s[1]=="pilot" else
               "诊断续跑开发" if s[1]=="S" else "轨迹 "+s[1]+" 开发")
        c=costs[stage]
        c.update(n=1,ok=int(row["stop"]!="error"),retry=int(file.name.endswith("-2.response.json")),
                 inp=row["usage"]["input"],cache=row["usage"]["cacheRead"],out=row["usage"]["output"],ms=row["ms"])
        if row["stop"]=="error":
            transport[row.get("transportError") or str(row.get("httpStatus"))]+=1
    allcost=sum(costs.values(),Counter())
    cost_table=[[name,c["n"],c["ok"],c["retry"],c["inp"],c["cache"],c["out"],f'{c["ms"]/1000:.2f}'] for name,c in sorted(costs.items())]
    cost_table.append(["合计",allcost["n"],allcost["ok"],allcost["retry"],allcost["inp"],allcost["cache"],allcost["out"],f'{allcost["ms"]/1000:.2f}'])
    pilot=[]
    for case in ("D01","D02"):
        for flag in (0,1):
            row=read(ROOT/"events"/f"pilot-{case}-{flag}.json")
            obj=row["artifact"] or {}
            pilot.append([case,"开放" if flag else "关闭",f'{row["expected"]["amount"]:.2f}',obj.get("amount","缺少 amount"),
                          obj.get("decision","缺失"),"通过" if row["success"] else "失败"])
    png=out/"paired-outcomes.png"
    font=Path("C:/Windows/Fonts/msyh.ttc")
    if font.exists():
        font_manager.fontManager.addfont(str(font))
        plt.rcParams["font.family"]=font_manager.FontProperties(fname=str(font)).get_name()
    fig,(ax,bx)=plt.subplots(1,2,figsize=(10,4),layout="constrained",gridspec_kw={"width_ratios":[1.4,1]})
    palette=["#3a5874","#1f796d","#ba7039","#70558e"]
    for j,a in enumerate(arms):
        heights=[correct([r for r in by_arm[a] if r["family"]==f]) for f in fams]
        positions=[i+(j-(len(arms)-1)/2)*.19 for i in range(len(fams))]
        ax.bar(positions,heights,width=.17,color=palette[j],label=LABEL[a])
        for x,y in zip(positions,heights):
            ax.text(x,y+.07,str(y),ha="center",fontsize=8)
    ax.set(xticks=range(len(fams)),xticklabels=[FAMILY.get(f,f) for f in fams],ylim=(0,4.7),yticks=range(5),
           ylabel="完整正确交件数（每族四题）",title="跨任务族盲评")
    ax.legend(loc="upper center",bbox_to_anchor=(.5,-.12),ncol=2,frameon=False)
    for i,row in enumerate(rounds):
        before,after=row[3:5]
        bx.scatter(i,before[0],marker="o",facecolors="white",edgecolors="#666",label="父版误收数" if i==0 else None)
        if isinstance(after,list):
            bx.scatter(i-.12,after[0],marker="x",color="#aa463e",label="候选误收数" if i==0 else None)
            bx.scatter(i+.12,after[1],marker="+",color="#31567d",label="候选误拒数" if i==0 else None)
        else:
            bx.text(i,.12,"缺",ha="center",fontsize=9)
    bx.set(xticks=range(len(rounds)),xticklabels=[r[0] for r in rounds],yticks=range(5),ylim=(-.2,4.2),
           title="全部提案的开发资格检查",ylabel="错误数（4 个错误件，3 个正确件）")
    bx.tick_params(axis="x",labelrotation=35)
    bx.legend(loc="upper center",bbox_to_anchor=(.5,-.15),frameon=False,ncol=2,fontsize=8)
    fig.savefig(png,dpi=200)
    fig.savefig(out/"paired-outcomes.pdf")
    plt.close(fig)
    body=["# 普通工程交件上的单 Pi 递归自改进",
          "2026-11-21。两条独立开发轨迹从相同平台根版本开始，各获得三次提案机会。资格误收下降与正确件误拒上升同时出现，五个可执行候选因此被拒。另有一次提案在允许的重试后仍无响应。三份主评价检查点最终具有相同版本散列，配对结果的波动只能用于描述这一固定策略的运行变异。本研究没有识别出可归因于持久策略更新的迁移收益。",
          "## 平台试点和前序失败复现",
          "前序批次中的同一 D01 记录给出 0、1、4、7、10 s 五个时点。当前运行的浓度与流量逐行相乘后，按实际时间间隔积分得到 101.93685 mg；前序交件为 78.79 mg。格式验收没有读取数值来源。旧模型没有计算工具，旧提案只能增删四种格式检查。此前四次没有 HTTP 状态的尝试已由离线账本复核，其具体网络原因仍未知。",
          md_table(["旧开发题","计算器","参考值 mg","提交 amount","提交 decision","完整交付"],pilot),
          "本次把表达式解释器和可选的数值复核式作为两臂共用的平台改动。两道旧题中，开放计算器后数值均正确，完整交付仍受判定字段影响。每题每种条件仅调用一次，提示也随接口变化，不能由此估计普遍的工具效应。",
          "## 开发与独立接受",
          md_table(["机会","父版完整交付","候选完整交付","父版资格 [误收,误拒]","候选资格 [误收,误拒]","结果"],rounds),
          "每次接受都要求原有正确字段保持，数值误收和正确误拒均不升高。五个有效候选都启用了 covered，要求所有数值带有一致复核式。这能拒绝两份被篡改的数值，也会拒绝一份合法且数值正确、未附复核式的交件。每轮拒绝后继续加载原父版。本批没有发生部署后的回滚。",
          "十个实际配对验证输入中，父版数值正确 6/10，候选数值正确 0/10；两者完整交付均为 0/10。开发题的自然语言任务没有明确列出小写枚举，而审计严格匹配 release 或 hold。二十份交件都使用了大写。仅作离线诊断时，忽略大小写后父、子判定各有 8/10 正确。这是平台指令与评分之间的限制，原始评分和拒绝决定均保留。开发提案读取原文件、交件、参考值、字段正误和表达式错误，主轨迹获得的资格反馈只有汇总计数。",
          "诊断续跑 S 在首次盲评前另立协议，从轨迹 A 保留版本出发。研究者向 Pi 展示三条资格反例。两次返回均把策略放在任务交件的 artifact 外壳内，并写入未注册的 calculator 检查名，独立加载器拒绝两次提案。两次均有模型文本，已与传输失败分别记录。此续跑继承了 A 的开发经验，不能充作第三条独立轨迹。",
          "## 跨任务族配对盲评",
          "独立发布的 v1.0.0 公共包提供 12 个配对留出实例，每族四个。研究宿主经 dispatch 派发，Pi 只收到 task.json 的任务说明、settings.json 和 records.json。所有输出先封存，再经 grade 接口离线判定。实验使用合成工程维护记录；开发侧是清水示踪剂积分，留出侧涉及紧固件状态、维修套件配套和调试工序，不能据此推断真实现场或 CFD 求解能力。",
          md_table(["留出族",*[LABEL[a] for a in arms]],family_table),
          md_table(["版本","有效 JSON","完整交付","数值错误误收","正确交件误拒","全部不合格件误收","无数值"],summary),
          "数值误收的分母仅含实际交出数值、且独立评分器判定该数值错误的交件。全部不合格件包含判定、证据或格式错误。正确误拒以三个字段均正确的交件为分母。有效 JSON 指能解析出非空 JSON 的响应，研究分母始终保留全部 12 个输入。",
          "48 份留出交件的答案字段均直接提交数值，均另附复核式。部分复核式使用 amount 而非所需的 /amount 路径，或产生计算错误。部署根版本只检查交件是对象且答案表达式成功展开，没有用复核式独立验证数值。因此四臂全部 19 份数值错误交件均通过了 agent 的验收。",
          md_table(["配对版本 vs 固定基线","单独成功","单独失败","同结果","完整率差（百分点）"],paired),
          "同一实例跨臂重复派发保留同一实例身份。三种任务族不足以支撑总体泛化率估计。两条轨迹各自锁定版本；相同版本散列不合并交件或重复使用回答。诊断续跑的评价顺序晚于主评价三臂，另有顺序混杂。",
          "![各任务族完整交付与所有提案的资格检查](evidence/engineering-20261121/report/paired-outcomes.png)",
          "## 逐题配对",
          md_table(["实例","任务族",*[LABEL[a] for a in arms]],[[name,FAMILY[indexed[name,"base"]["family"]],*["通过" if indexed[name,a]["full"] else "失败" for a in arms]] for name in item_order]),
          "每次交件的数值、外部验收、字段判定、表达式和复核式计数见[逐交件表](evidence/engineering-20261121/report/paired.csv)。",
          "## 请求成本和复核",
          md_table(["阶段","尝试","有响应","重试","非缓存输入 tokens","缓存读取 tokens","输出 tokens","累计调用秒"],cost_table),
          "无响应诊断按实际记录为 "+str(dict(transport))+"。供应商账单与权重散列不可得，失败尝试的未上报费用未知。调用历时为各次会话时间之和；没有把模型计费配置内的零值作为实际费用。",
          f"离线复核共验证 {audit_result['verified_sessions']} 个唯一 Pi 会话、父子策略和六个主轨迹提案机会，重新提交 {len(rows)} 份已封存交件给同一冻结评分接口。开发参考量另从公开 CSV 数值独立积分。格式资格中的同源共错说明模型自己给出的两个一致表达式不能充作独立真值。过去批次的 0/6 成绩、误收和原始快照均单独保留。",
          "[文献与研究边界](WATER_DESIGN.md) · [冻结主协议](ENGINEERING_PROTOCOL.md) · [原始证据](evidence/engineering-20261121/) · [独立复核](audit_engineering.py) · [论文用矢量图](evidence/engineering-20261121/report/paired-outcomes.pdf)"]
    (HOME/"ENGINEERING_RESULTS.md").write_text("\n\n".join(body)+"\n",encoding="utf8")
    (out/"summary.json").write_text(json.dumps(dict(audit=audit_result,cost=allcost,per_family=family_table,
         metrics=summary,paired=paired,rounds=rounds),ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    generate()
