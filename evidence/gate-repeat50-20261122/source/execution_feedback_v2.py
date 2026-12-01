"""Expose calculator results for an agent's next execution step, without reference answers."""
import json
import math

from engineering_calc import GUIDE, materialize


def execute_two_stage(driver, label, policy, case):
    """Two budgeted requests with one fixed policy; persist each through the supplied driver."""
    initial = (case["contract"]+"\nTask settings: "+json.dumps(case["settings"])
               +"\n"+GUIDE+"\n"+json.dumps(case["files"],ensure_ascii=False))
    draft = driver.single(label+"-draft",policy["task"],initial)
    final = driver.single(label+"-final",policy["task"],continuation_prompt(case,draft))
    return dict(draft=execution_feedback(case,draft),
                final=execution_feedback(case,final))


def execution_feedback(case, raw):
    artifact, expressions, witnesses, errors = materialize(raw, case["files"])
    return dict(task_contract=case["contract"], settings=case["settings"],
                resolved_artifact=artifact, evaluated_expressions=expressions,
                evaluated_witnesses=witnesses, calculator_errors=errors)


def continuation_prompt(case, raw):
    return (
        "The calculator has executed your previous output. Review its actual results against "
        "the task settings and source files. Return your final complete artifact. "
        "Check that amount and decision are mutually consistent. "
        "You may correct the calculation or decision using the original source data. "
        "Return exactly one JSON object, with artifact and optional witnesses. "
        "Do not include prose or Markdown fences.\n"+GUIDE+"\n"
        + json.dumps(dict(execution=execution_feedback(case,raw),files=case["files"]),
                     ensure_ascii=False)
    )


def decision_consistent(artifact, settings):
    """Local diagnostic only. It does not establish that the reported amount is correct."""
    if not isinstance(artifact,dict):
        return None
    amount = artifact.get("amount")
    if type(amount) not in (int,float) or not math.isfinite(amount):
        return None
    expected = "release" if amount <= settings["capacity_L"] else "hold"
    return artifact.get("decision") == expected
