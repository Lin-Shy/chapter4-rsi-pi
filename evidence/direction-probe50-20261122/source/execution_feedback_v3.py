"""Explicit output types and source-free consistency feedback; never rewrites answers."""
import json
import math
from engineering_calc import GUIDE
from execution_feedback_v2 import execution_feedback as calculator_feedback

SCHEMA = ('artifact must contain decision as "release" or "hold", amount as a finite numeric litre value '
          '(or a calculator expression resolving to it), and evidence as a JSON array of exact input '
          'data filenames, for example ["meter.csv"]. Evidence must not be an object. '
          'Optional witnesses use JSON pointer keys such as "/amount".')


def execution_feedback(case,raw):
    result=calculator_feedback(case,raw)
    artifact=result["resolved_artifact"]
    issues=[]
    if not isinstance(artifact,dict):
        issues.append("artifact must be an object")
    else:
        amount=artifact.get("amount")
        valid=type(amount) in (int,float) and math.isfinite(amount)
        if not valid:
            issues.append("amount must resolve to a finite number")
        if artifact.get("decision") not in ("release","hold"):
            issues.append("decision must be release or hold")
        evidence=artifact.get("evidence")
        if not isinstance(evidence,list) or not all(isinstance(x,str) for x in evidence):
            issues.append("evidence must be an array of filename strings")
        elif sorted(evidence)!=sorted(case["files"]):
            issues.append("evidence filenames differ from supplied data filenames")
        if valid:
            expected="release" if amount<=case["settings"]["capacity_L"] else "hold"
            if artifact.get("decision")!=expected:
                issues.append("decision contradicts the reported amount and capacity_L")
            for key,value in result["evaluated_witnesses"].items():
                if key not in ("/amount",):
                    issues.append("witness key must be the JSON pointer /amount")
                if type(value) in (float,int) and abs(value-amount)>1e-8:
                    issues.append("reported amount disagrees with evaluated witness")
    result["internal_consistency_issues"]=issues
    result["scope"]="These checks do not establish the correct volume from source data."
    return result


def execute_two_stage(driver,label,policy,case):
    initial=(case["contract"]+"\nTask settings: "+json.dumps(case["settings"])
             +"\n"+GUIDE+"\n"+SCHEMA+"\n"+json.dumps(case["files"]))
    draft=driver.single(label+"-draft",policy["task"],initial)
    feedback=execution_feedback(case,draft)
    prompt=("Review the actual calculator results and internal consistency issues using original files. "
            "Return exactly one JSON object with artifact and optional witnesses; no prose or Markdown. "
            +SCHEMA+"\n"+GUIDE+"\n"+json.dumps(dict(execution=feedback,files=case["files"])))
    final=driver.single(label+"-final",policy["task"],prompt)
    return dict(draft=feedback,final=execution_feedback(case,final))
