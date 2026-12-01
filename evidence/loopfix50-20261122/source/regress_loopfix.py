"""Exercise normal two-stage task entry using recorded development responses."""
import tempfile
from pathlib import Path
from audit_water import decode
from engineering_study import read
import loopfix_study as study


class RecordedDriver:
    def __init__(self, outputs):
        self.outputs=iter(outputs)
        self.requests=[]

    def single(self,label,system,user):
        self.requests.append(dict(label=label,system=system,user=user))
        return decode(next(self.outputs))


def main():
    prior=study.HOME/"evidence/loop50-20261122"
    p=read(prior/"plan.json")
    original=study.OUT
    try:
        with tempfile.TemporaryDirectory(prefix="loopfix-regression-") as directory:
            study.OUT=Path(directory)
            (study.OUT/"events").mkdir()
            for number,block in enumerate(p["rounds"],1):
                outputs=[read(prior/"calls"/f"format-dev{number}-{stage}.response.json")["output"]
                         for stage in ("draft","final")]
                driver=RecordedDriver(outputs)
                result=study.run_task(driver,f"case{number}",p["parent"],block["current"])
                assert result["success"]
                assert len(driver.requests)==2
                assert all(r["system"]==p["parent"]["task"] for r in driver.requests)
                final=driver.requests[-1]["user"]
                assert "exactly one JSON object" in final and "Do not include prose" in final
                assert "resolved_artifact" in final and "Task settings" not in final
                assert "capacity_L" in final and block["current"]["contract"] in final
            driver=RecordedDriver(['{}','Explanation before {"amount": 1}'])
            bad=study.run_task(driver,"malformed",p["parent"],p["rounds"][0]["current"])
            assert bad["artifact"] is None and not bad["success"]
    finally:
        study.OUT=original
    print("Normal-entry regression passed: two valid final artifacts and strict malformed-output failure.")


if __name__=="__main__":
    main()
