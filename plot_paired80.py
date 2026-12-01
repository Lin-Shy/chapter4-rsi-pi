"""Paper figure for blind handoffs and checkpoint retention; needs no model or grader."""
import csv
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt,font_manager

root=Path(__file__).resolve().parent/"evidence/paired80-20261122"
def rows(name):
    with (root/name).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))

font=Path("C:/Windows/Fonts/msyh.ttc")
if font.exists():
    font_manager.fontManager.addfont(str(font))
    plt.rcParams["font.family"]=font_manager.FontProperties(fname=str(font)).get_name()
data=rows("paired.csv")
families=list(dict.fromkeys(r["family"] for r in sorted(data,key=lambda r:int(r["slot"]))))
labels={"Compute the guaranteed":"装配间隙","Find total reachable":"连通负载","Find the minimum":"材料下料"}
retention=rows("development-retention.csv")
fig,(left,right)=plt.subplots(1,2,figsize=(9,3.5),layout="constrained")
for j,(arm,name,color) in enumerate([("base","固定基线","#485c75"),("A","轨迹 A","#217466"),("B","轨迹 B","#bd713e")]):
    for i,family in enumerate(families):
        n=sum(r["passed"]=="True" for r in data if r["family"]==family and r["arm"]==arm)
        x=i+(j-1)*.23
        left.bar(x,n,.21,color=color,label=name if not i else None)
        left.text(x,n+.07,str(n),ha="center",fontsize=9)
left.set(xticks=range(3),xticklabels=[next(v for k,v in labels.items() if f.startswith(k)) for f in families],
         yticks=range(5),ylim=(0,4.45),title="独立留出任务完整交付",ylabel="通过数（每族四题）")
left.legend(loc="upper center",bbox_to_anchor=(.5,-.14),ncol=3,frameon=False)
for j,(arm,marker,color) in enumerate([("A","o","#217466"),("B","s","#bd713e")]):
    for i,key in enumerate(("weighing_FA","flow_FA")):
        values=[3]+[int(r[key]) for r in retention if r["arm"]==arm]
        right.plot([x+(j-.5)*.06 for x in range(4)],values,marker=marker,color=color,
                   linestyle=["-","--"][i],markerfacecolor="white" if i else color,
                   label=arm+" · "+["称重","流量"][i])
right.set(xticks=range(4),xticklabels=["根版本","第 1 轮","第 2 轮","第 3 轮"],yticks=range(4),
          ylim=(-.2,3.3),title="各轮部署版本的开发回放",ylabel="错误数值被放行（每类三件）")
right.legend(loc="upper center",bbox_to_anchor=(.5,-.14),ncol=2,frameon=False)
for ax in (left,right): ax.spines[["right","top"]].set_visible(False)
for ext in ("png","pdf"): fig.savefig(root/("paired-outcomes."+ext),dpi=180)
