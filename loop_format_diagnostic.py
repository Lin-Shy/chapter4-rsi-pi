"""Post-study host-format repair on exposed development inputs, four additional calls."""
from engineering_calc import GUIDE
from engineering_study import read, sha
from execution_feedback import continuation_prompt, execution_feedback
from loop_study import OUT, HOME, plan
from paired_slot_host import store_new
import replay50 as host
import json


def main():
    p=plan()
    host.OUT=OUT
    store_new(OUT/"format-diagnostic-plan.json",dict(
        frozen_main_seal=sha(OUT/"loop-results-seal.json"),
        prior_requests=42,additional_limit=4,inputs="two already exposed current development tasks",
        change="Repeat exact JSON-only output contract and calculator guide at final stage",
        author="researcher",candidate_policy="unchanged original parent"))
    driver=host.Driver()
    results=[]
    try:
        for number,block in enumerate(p["rounds"],1):
            case=block["current"]
            user=case["contract"]+"\nTask settings: "+json.dumps(case["settings"])+"\n"+GUIDE+"\n"+json.dumps(case["files"])
            raw=driver.single(f"format-dev{number}-draft",p["parent"]["task"],user)
            prompt=(continuation_prompt(case,raw)+"\nReturn exactly one JSON object and no prose or Markdown fences. "
                    "Use the artifact and optional witnesses envelope.\n"+GUIDE)
            final=driver.single(f"format-dev{number}-final",p["parent"]["task"],prompt)
            results.append(dict(draft=execution_feedback(case,raw),final=execution_feedback(case,final)))
    finally:
        driver.close()
    store_new(OUT/"format-diagnostic-results.json",results)
    print([r["final"]["resolved_artifact"] for r in results])


if __name__=="__main__":
    main()
