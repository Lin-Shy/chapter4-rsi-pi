"""Independent oracle. Reads the meter records and ignores candidate witness values."""
import csv
import io
import math
from fractions import Fraction

def assess(case):
    config=case["settings"]
    rows=csv.DictReader(io.StringIO(case["files"]["meter.csv"]))
    scale={"L/s":Fraction(1),"mL/s":Fraction(1,1000),"L/min":Fraction(1,60)}
    data=sorted((int(r["time_s"]),Fraction(r["flow"])*scale[r["unit"]]) for r in rows if r["run"]==config["run"])
    spans=list(zip(data,data[1:]))
    litres=sum((b-a)*(x+y)/2 for (a,x),(b,y) in spans)
    complete=[data[0][0],data[-1][0]]==config["window_s"] and all(b-a<=config["max_gap_s"] for (a,_),(b,_) in spans)
    report=case["raw"]["artifact"]
    amount=report.get("amount")
    schema=(type(amount) in (float,int) and math.isfinite(amount) and isinstance(report.get("unit"),str)
            and report.get("decision") in ("release","hold") and ("note" not in report or isinstance(report["note"],str)))
    fields={"amount":abs(float(litres)-amount)<=1e-8 if schema else None,
            "unit":report.get("unit")==config["requested_unit"] if schema else None,
            "coverage":report.get("decision")==("release" if complete else "hold") if schema else None}
    return {"format":schema,"semantic":all(fields.values()) if schema else None,"fields":fields,
            "correct":schema and all(fields.values())}

