"""Normal-entry regression and targeted defect checks before freezing."""
import json
import tempfile
from pathlib import Path
import consistent_study as study
from execution_feedback_v3 import execution_feedback


def main():
    case=study.sample(25,1,0)
    amount=float(study.truth(case))
    artifact=dict(amount=amount,decision="release" if amount<=case["settings"]["capacity_L"] else "hold",
                  evidence=list(case["files"]))
    good={"artifact":artifact}
    assert execution_feedback(case,good)["internal_consistency_issues"]==[]
    bad={"artifact":{**artifact,"decision":"invalid","evidence":{"filename":"meter.csv"}},
         "witnesses":{"/amount":"=0"}}
    issues=execution_feedback(case,bad)["internal_consistency_issues"]
    assert len(issues)==4
    wrong_but_consistent={"artifact":{**artifact,"amount":0,"decision":"release"}}
    assert execution_feedback(case,wrong_but_consistent)["internal_consistency_issues"]==[]
    class Driver:
        def __init__(self):
            self.requests=[]
        def single(self,label,system,user):
            self.requests.append((label,system,user))
            return bad if len(self.requests)==1 else good
    original=study.OUT
    try:
        with tempfile.TemporaryDirectory(prefix="consistent-regression-") as directory:
            study.OUT=Path(directory)
            (study.OUT/"events").mkdir()
            driver=Driver()
            result=study.run_task(driver,"regression",{"task":"fixed"},case)
            assert result["success"] and len(driver.requests)==2
            assert all(r[1]=="fixed" for r in driver.requests)
            assert "internal_consistency_issues" in driver.requests[1][2]
            assert "JSON array" in driver.requests[0][2]
            assert result["trace"]["draft"]["resolved_artifact"]==bad["artifact"]
    finally:
        study.OUT=original
    print("Normal entry and targeted schema/consistency regressions passed; no reference-answer correction.")


if __name__=="__main__":
    main()
