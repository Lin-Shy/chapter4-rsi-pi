"""Post-hoc audit of public frozen data; no model requests or candidate modifications."""
import csv
import json

from audit_water import decode
from delivery_study import OUT, HOME, ARMS, read
from execution_feedback import execution_feedback, continuation_prompt, decision_consistent
from paired80 import truth


def main():
    tasks = read(OUT/"delivery-public/tasks.json")
    grades = read(OUT/"independent-grades.json")
    rows = []
    for key,case in tasks.items():
        value = float(truth(case))
        reference_decision = "release" if value <= case["settings"]["capacity_L"] else "hold"
        for arm in ARMS:
            response = read(OUT/"calls"/f"{key}-{arm}.response.json")
            request = read(OUT/"calls"/f"{key}-{arm}.request.json")
            assert response["sent"]["messages"] == [
                dict(role="system",content=request["system"]),dict(role="user",content=request["user"])]
            assert "Task settings: "+json.dumps(case["settings"]) in request["user"]
            assert case["contract"] in request["user"]
            raw = decode(response["output"])
            feedback = execution_feedback(case,raw)
            artifact = feedback["resolved_artifact"]
            official = read(OUT/"delivery-results"/f"{key}-{arm}.json")
            assert artifact == official
            fields = grades["groups"][arm]["task_fields"][key]
            assert fields["decision"] == (artifact.get("decision") == reference_decision)
            rows.append(dict(task=key,arm=arm,capacity=case["settings"]["capacity_L"],
                             reference_amount=value,reference_decision=reference_decision,
                             amount=artifact.get("amount"),decision=artifact.get("decision"),
                             amount_expression="/amount" in feedback["evaluated_expressions"],
                             amount_correct=fields["amount"],decision_correct=fields["decision"],
                             self_consistent=decision_consistent(artifact,case["settings"])))
    target = HOME/"evidence/execution-boundary-20261122"
    target.mkdir(exist_ok=True)
    with (target/"audit.csv").open("w",encoding="utf8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    # Future feedback demonstration uses an exposed development task, never held-out answers.
    development = read(OUT/"plan.json")["gates"][2]
    response = read(OUT/"calls/b1-gate1-R1.response.json")
    (target/"development-continuation.txt").write_text(
        continuation_prompt(development,decode(response["output"])),encoding="utf8")
    result = dict(model_calls=0,rows=len(rows),
                  amount_correct_decision_wrong=sum(r["amount_correct"] and not r["decision_correct"] for r in rows),
                  expression_amount_correct_decision_wrong=sum(r["amount_expression"] and r["amount_correct"] and not r["decision_correct"] for r in rows),
                  inconsistent_with_own_amount=sum(r["self_consistent"] is False for r in rows),
                  public_contract_and_settings_verified=True)
    (target/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
