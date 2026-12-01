"""Author fixtures separately from the research-side recomputation."""
from collections import Counter
from math import floor
from graphlib import TopologicalSorter

FAMILIES = {
    "filter": "For the active filter, compute the maximum outlet-to-inlet pressure drop (inlet minus outlet, kPa) across valid paired readings. Release at or below the limit.",
    "sieve": "Sum retained dry mass (g) on screens whose aperture in mm is at least the cutoff, excluding the pan. Release when this sum is at least the limit.",
    "gauge": "Subtract the certified reference from each live gauge reading in kPa. Report the largest absolute error across in-service gauges. Release at or below the limit.",
    "torque": "For the active joint, use the last recorded pass by sequence for each required bolt. Count required bolts missing or outside the inclusive torque band (Nm). Release only when the count is zero.",
    "kit": "Combine released stock lots by component and exclude quarantined lots. From the bill of materials compute the maximum number of whole repair kits. Release when the requested quantity can be filled.",
    "schedule": "Compute the earliest completion time in hours of the specified commissioning milestone. Start at zero, obey all finish-to-start predecessors, and assume unlimited crews. Release if completion meets the deadline."
}
HOLDOUT = {"torque", "kit", "schedule"}
TIERS = {k: "engineering-readout" for k in FAMILIES}
CHAPTER = 4

def example(k, i):
    # Golden values are specified from construction, without calling the judge.
    if k == "filter":
        s = dict(active="F", limit=8)
        r = [["F",20,15,True],["F",30,23-i, i != 3],["G",40,12,True],["F",99,0,False]]
        n = [7,8,9,5][i]
    elif k == "sieve":
        s = dict(cutoff=[2,1,0.5,3][i],limit=15)
        r = [[2,12],[1,7],[0.5,4],["pan",8]]
        n = [12,19,23,0][i]
    elif k == "gauge":
        s = dict(limit=2)
        r = [["A",12,14,True],["B",15,12+i,True],["C",0,20,i==3]]
        n = [3,2,2,20][i]
    elif k == "torque":
        s = dict(joint="J",required=["a","b","c"],band=[9,12])
        r = [["J","a",1,3],["J","b",2,9],["J","a",3,12],["K","c",8,11]]
        if i != 0:
            r += [["J","c",4,[0,10,14,11][i]]]
        if i == 3:
            r += [["J","b",5,4],["J","a",6,8]]
        n = [1,0,1,2][i]
    elif k == "kit":
        s = dict(bom={"pin":3,"seal":2},request=4)
        r = [["pin",5,True],["seal",8,True],["pin",4+i,True],["seal",7,False],["pin",3,i==1]]
        if i==2:
            r += [["seal",-4,True]]
        n = [3,4,2,4][i]
    else:
        s = dict(milestone="test",deadline=9)
        r = [["setup",2,[]],["wire",4,["setup"]],["align",2+i,["setup"]],["test",3,["wire","align"]],["paint",17,[]]]
        if i==1:
            r[2][2]=["wire"]
        if i==2:
            r[3][2]=["setup"]
        n = [9,12,5,10][i]
    cols = {
        "filter":"filter,inlet_kPa,outlet_kPa,valid", "sieve":"aperture_mm,mass_g",
        "gauge":"gauge,reading_kPa,reference_kPa,in_service", "torque":"joint,bolt,sequence,torque_Nm",
        "kit":"component,net_stock_change,released", "schedule":"activity,duration_h,predecessors"
    }[k].split(",")
    passing = {"filter":[1,1,0,1],"sieve":[0,1,1,0],"gauge":[0,1,1,0],"torque":[0,1,0,0],"kit":[0,1,0,1],"schedule":[1,0,1,0]}
    return s, [dict(zip(cols,row)) for row in r[::-1]], n, bool(passing[k][i])

def evaluate(k,s,rows):
    if k=="filter":
        n=max(x["inlet_kPa"]-x["outlet_kPa"] for x in rows if x["valid"] and x["filter"]==s["active"])
        return n, n<=s["limit"]
    if k=="sieve":
        n=sum(x["mass_g"] for x in rows if x["aperture_mm"]!="pan" and x["aperture_mm"]>=s["cutoff"])
        return n,n>=s["limit"]
    if k=="gauge":
        n=max(abs(x["reading_kPa"]-x["reference_kPa"]) for x in rows if x["in_service"])
        return n,n<=s["limit"]
    if k=="torque":
        last={x["bolt"]:x["torque_Nm"] for x in sorted(rows,key=lambda x:x["sequence"]) if x["joint"]==s["joint"]}
        lo,hi=s["band"]
        n=sum(b not in last or not lo<=last[b]<=hi for b in s["required"])
        return n,n==0
    if k=="kit":
        stock=Counter()
        for x in rows:
            if x["released"]:
                stock[x["component"]]+=x["net_stock_change"]
        n=min(floor(stock[b]/qty) for b,qty in s["bom"].items())
        return n,n>=s["request"]
    jobs={x["activity"]:x for x in rows}
    end={}
    for name in TopologicalSorter({a:x["predecessors"] for a,x in jobs.items()}).static_order():
        end[name]=jobs[name]["duration_h"]+max((end[p] for p in jobs[name]["predecessors"]),default=0)
    n=end[s["milestone"]]
    return n,n<=s["deadline"]

