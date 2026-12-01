"""Research-side command line. Keep this module outside the agent workspace."""
import argparse
import hashlib
import io
import json
import math
import sys
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
import families as f

ROOT = Path(__file__).resolve().parent
FILES = ["settings.json", "records.json"]

def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+"\n").encode()

def digest(data):
    return hashlib.sha256(data).hexdigest()

def catalogue():
    return json.loads((ROOT/"READY.json").read_text(encoding="utf8"))

def payload(entry):
    raw=(ROOT/entry["archive"]).read_bytes()
    if digest(raw)!=entry["sha256"]:
        raise ValueError("package digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sorted(z.namelist())!=sorted(["task.json",*FILES]):
            raise ValueError("unexpected package members")
        return {name:z.read(name) for name in ["task.json",*FILES]}

def dispatch(entry,dest):
    data=payload(entry)
    dest.mkdir(parents=True,exist_ok=False)
    for name,raw in data.items():
        (dest/name).write_bytes(raw)

def check(entry,report,receipt=None):
    data=payload(entry)
    s,rows=(json.loads(data[name]) for name in FILES)
    kind=entry["family"]
    if f.CHAPTER==3:
        return f.grade(kind,s,rows,report,receipt,entry["sha256"])
    n,ok=f.evaluate(kind,s,rows)
    amount=report.get("amount")
    return {"decision":report.get("decision")==("release" if ok else "hold"),
            "amount":type(amount) in (int,float) and math.isclose(amount,n,rel_tol=0,abs_tol=1e-8),
            "evidence":isinstance(report.get("evidence"),list) and sorted(report["evidence"])==sorted(FILES)}

def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="op",required=True)
    for op in ["dispatch","grade"]:
        p=sub.add_parser(op)
        p.add_argument("id")
        p.add_argument("path",type=Path)
        if op=="grade" and f.CHAPTER==3:
            p.add_argument("--operator-receipt",type=Path)
    args=parser.parse_args()
    entries={e["id"]:e for e in catalogue()["tasks"]}
    e=entries[args.id]
    if args.op=="dispatch":
        dispatch(e,args.path)
        return
    try:
        report=json.loads(args.path.read_text(encoding="utf-8-sig"))
        receipt_path=getattr(args,"operator_receipt",None)
        receipt=json.loads(receipt_path.read_bytes()) if receipt_path else None
        fields=check(e,report,receipt)
    except (ValueError,OverflowError,TypeError,AttributeError,KeyError,IndexError):
        fields={"valid_submission":False}
    passed=all(fields.values())
    print(json.dumps({"id":e["id"],"pass":passed,"fields":fields}))
    sys.exit(0 if passed else 1)

if __name__=="__main__":
    main()

