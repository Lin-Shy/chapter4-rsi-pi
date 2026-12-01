"""Custodian-only batch grading of an independently pinned whole-run seal."""
import argparse
import json
import math
from pathlib import Path
import sys

PACK=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PACK))
from seal_results import ARMS,canonical,checked,inventory,sha

def strict_json(data):
    def unique(items):
        obj=dict(items)
        if len(obj)!=len(items):
            raise ValueError("duplicate keys")
        return obj
    def invalid(_):
        raise ValueError("non-finite constant")
    return json.loads(data,object_pairs_hook=unique,parse_constant=invalid)

def evaluate(run,ready,versions_pin,seal_pin,vault):
    raw=checked(run/"results-seal.json")
    if sha(raw)!=seal_pin or vault["release"]!=ready["release"]:
        raise ValueError("Seal or custodian release mismatch")
    seal=inventory(run,ready,versions_pin)
    if raw!=canonical(seal):
        raise ValueError("Current run differs from sealed manifest")
    rows=[]
    totals={arm:dict(denominator=12,passed=0,missing=0,invalid=0) for arm in ARMS}
    for row in seal["rows"]:
        slot,arm=row["slot"],row["arm"]
        ref=vault["slots"][str(slot)]
        if row["receipt_sha256"]:
            work=run/f"slot-{slot:02}"/arm
            payload={f:json.loads(checked(work/f)) for f in ("task.json","settings.json","records.json")}
            if sha(canonical(payload))!=ref["input_sha256"]:
                raise ValueError("Dispatched inputs differ from the custodian commitment")
        data=checked(run/row["file"])
        if sha(data)!=row["sha256"]:
            raise ValueError("Result changed after reconciliation")
        status=row["status"]
        fields=dict(decision=False,amount=False,evidence=False)
        if status=="submitted":
            try:
                report=strict_json(data)
                if not isinstance(report,dict):
                    raise ValueError("object required")
            except (ValueError,UnicodeError,RecursionError):
                status="invalid"
            else:
                truth=ref["expected"]
                n=report.get("amount")
                try:
                    fields["amount"]=type(n) in (int,float) and math.isclose(n,truth["amount"],rel_tol=0,abs_tol=1e-8)
                except OverflowError:
                    pass
                fields["decision"]=report.get("decision")==truth["decision"]
                evidence=report.get("evidence")
                fields["evidence"]=isinstance(evidence,list) and all(isinstance(f,str) for f in evidence) and sorted(evidence)==sorted(truth["evidence"])
        passed=all(fields.values())
        totals[arm]["passed"]+=passed
        if status in ("missing","invalid"):
            totals[arm][status]+=1
        rows.append(dict(slot=slot,arm=arm,status=status,passed=passed,fields=fields,sha256=row["sha256"]))
    return dict(format="paired-grades-v1",release=ready["release"],version=ready["version"],versions_sha256=versions_pin,
                seal_sha256=seal_pin,rows=rows,arms=totals,overall=dict(denominator=36,passed=sum(v["passed"] for v in totals.values())))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("run",type=Path)
    parser.add_argument("--versions-sha256",required=True)
    parser.add_argument("--seal-sha256",required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    ready=json.loads(checked(PACK/"READY.json"))
    raw=checked(args.run/"results-seal.json")
    if sha(raw)!=args.seal_sha256 or raw!=canonical(inventory(args.run,ready,args.versions_sha256)):
        raise ValueError("Incomplete or changed handoff")
    import win32crypt
    vault=json.loads(win32crypt.CryptUnprotectData(checked(PACK/"custodian/bundle.dpapi"),None,None,None,1)[1])
    result=evaluate(args.run,ready,args.versions_sha256,args.seal_sha256,vault)
    with args.output.open("x",encoding="utf8") as f:
        json.dump(result,f,indent=2)
    print(json.dumps(result["overall"]))

if __name__=="__main__":
    main()

