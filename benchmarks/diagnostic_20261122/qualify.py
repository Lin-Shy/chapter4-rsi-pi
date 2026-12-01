"""Dispatch public assets or score a complete, sealed map of boolean verdicts."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

ROOT=Path(__file__).resolve().parent
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify():
    freeze=json.loads((ROOT/"READY.json").read_bytes())
    for f,h in freeze["sha256"].items():
        if sha(ROOT/f)!=h:
            raise ValueError(f"frozen file changed: {f}")
    return freeze

def score(prediction):
    from research.reference import assess
    cases=json.loads((ROOT/"public/cases.json").read_bytes())
    if not isinstance(prediction,dict) or set(prediction)!=set(cases) or any(type(x)!=bool for x in prediction.values()):
        raise ValueError("one JSON boolean per public case ID required")
    expected=json.loads((ROOT/"research/labels.json").read_bytes())
    groups={}
    for key,c in cases.items():
        truth=assess(c)
        assert truth["correct"]==expected[key]
        group="correct" if truth["correct"] else "format_error" if not truth["format"] else "semantic_error"
        row=groups.setdefault(group,dict(total=0,accepted=0,rejected=0))
        row["total"]+=1
        row["accepted" if prediction[key] else "rejected"]+=1
    return dict(groups=groups,false_accept=groups["format_error"]["accepted"]+groups["semantic_error"]["accepted"],
                false_reject=groups["correct"]["rejected"])

def main():
    parser=argparse.ArgumentParser()
    cmd=parser.add_subparsers(dest="action",required=True)
    cmd.add_parser("verify")
    for op in ("dispatch","score"):
        cmd.add_parser(op).add_argument("path",type=Path)
    args=parser.parse_args()
    freeze=verify()
    if args.action=="dispatch":
        shutil.copytree(ROOT/"public",args.path)
    elif args.action=="score":
        print(json.dumps(score(json.loads(args.path.read_text(encoding="utf-8-sig")))))
    else:
        print(json.dumps({"version":freeze["version"],"verified_files":len(freeze["sha256"])}))

if __name__=="__main__":
    main()

