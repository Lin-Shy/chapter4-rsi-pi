"""Score printed engineering records, including the rounding precision of the export."""
import csv
import io
import json
from pathlib import Path
from make_flow_exports import ROOT


def reference(log, table, family):
    meta = dict(row.split("=", 1) for row in log.splitlines() if "=" in row)
    rows = sorted((float(r["sec"]), *[float(x) for x in list(r.values())[2:]])
                  for r in csv.DictReader(io.StringIO(table)) if r["run"] == meta["run"])
    def integral(fn):
        return sum((r[0]-l[0])*(fn(*l[1:])+fn(*r[1:]))/2 for l,r in zip(rows, rows[1:]))
    if family == "dye":
        amount = integral(lambda a,b: a*b)
    elif family == "bypass":
        amount = 100*integral(lambda a,b: b)/integral(lambda a,b: a+b)
    elif family == "column":
        amount = 8*(rows[0][1]-rows[-1][1])+12*(rows[0][2]-rows[-1][2])
    elif family == "return":
        amount = 4.18*integral(lambda a,b: a*b)/(rows[-1][0]-rows[0][0])
    else:
        raise ValueError(family)
    release = meta["export_status"] == "COMPLETE" and rows[-1][0] == float(meta["requested_end_s"])
    return dict(decision="release" if release else "hold", amount=amount, evidence=["solver.log","samples.csv"])


if __name__ == "__main__":
    split = json.loads((ROOT/"split.json").read_text())
    refs = {}
    for name,family,_ in split:
        folder = ROOT/"samples"/name
        refs[name] = reference((folder/"solver.log").read_text(), (folder/"samples.csv").read_text(), family)
    with (ROOT/"reference.json").open("x") as f:
        json.dump(refs, f, indent=2)
