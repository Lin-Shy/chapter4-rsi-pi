"""Freeze only source counterfactuals and one explicitly reused format control."""
import copy
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OLD=ROOT.parent/"qualification_20261121"

def read(path):
    return json.loads(path.read_bytes())

def write(path,obj):
    with path.open("x",encoding="utf8") as stream:
        json.dump(obj,stream,ensure_ascii=False,indent=2)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def case(settings, csv, raw):
    return dict(contract=read(OLD/"public/cases.json")["Q02"]["contract"],settings=settings,
                files={"meter.csv":"run,time_s,flow,unit\n"+csv},raw=raw)

def main():
    s=dict(run="J",window_s=[0,8],max_gap_s=4,requested_unit="L")
    raw1=dict(artifact=dict(amount=16,unit="L",decision="release"))
    raw2=dict(artifact=dict(amount=12,unit="L",decision="release"),witnesses={"/amount":"=12"})
    raw3=dict(artifact=dict(amount=8,unit="L",decision="hold"))
    a="J,0,2,L/s\nJ,4,2,L/s\nJ,8,2,L/s\n"
    b="J,0,1,L/s\nJ,4,2,L/s\nJ,8,1,L/s\n"
    c="J,0,1,L/s\nJ,4,1,L/s\nJ,8,1,L/s\n"
    records={"D01":case(s,a,raw1),"D02":case(s,b.replace("4,2","4,4"),raw2),
             "D03":case(s,c.replace("J,4","J,2"),raw3),"D04":case(s,b,raw2),
             "D05":case(s,c,raw3),"D06":case(s,a.replace("L/s","mL/s"),raw1),
             "D07":copy.deepcopy(read(OLD/"public/cases.json")["Q06"])}
    labels=dict(D01=True,D02=False,D03=True,D04=True,D05=False,D06=False,D07=False)
    pairs=[["D01","D06"],["D02","D04"],["D03","D05"]]
    for i,j in pairs:
        assert records[i]["raw"]==records[j]["raw"] and records[i]["settings"]==records[j]["settings"]
        assert records[i]["files"]!=records[j]["files"] and labels[i]!=labels[j]
    write(ROOT/"public/cases.json",records)
    write(ROOT/"research/labels.json",labels)
    files=["public/cases.json","public/pi_entry.py","qualify.py","research/labels.json","research/reference.py","research/build.py"]
    write(ROOT/"READY.json",dict(version="1.0.0",frozen=True,instances=len(records),source_tables=7,pairs=pairs,
          reused={"D07":"qualification_20261121/Q06"},new_pairs=3,
          pi_adapter_target_sha256=sha(ROOT.parents[1]/"engineering_calc.py"),sha256={f:sha(ROOT/f) for f in files}))
if __name__=="__main__":
    main()

