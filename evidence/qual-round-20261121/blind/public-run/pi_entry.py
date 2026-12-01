"""Public adapter to the existing Pi engineering acceptance functions; no reference import."""
import json
import sys
from pathlib import Path

def evaluate(cases,checks):
    from engineering_calc import materialize,verdict
    answers={}
    for key,case in cases.items():
        artifact,_,witnesses,errors=materialize(case["raw"],case["files"])
        answers[key]=bool(verdict(artifact,witnesses,errors,checks))
    return answers

if __name__=="__main__":
    # Optional third argument locates the existing Pi checkout after dispatch.
    checkout=Path(sys.argv[3]) if len(sys.argv)>3 else Path(__file__).resolve().parents[3]
    sys.path.insert(0,str(checkout))
    cases=json.loads(Path(sys.argv[1]).read_bytes())
    policy=json.loads(Path(sys.argv[2]).read_bytes())
    print(json.dumps(evaluate(cases,policy.get("policy",policy)["checks"])))

