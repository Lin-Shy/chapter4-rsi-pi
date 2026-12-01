"""Offline, researcher-authored controls. Never modifies frozen candidate policies."""
import copy
import json
from pathlib import Path

from order_study import OUT, plan, ARMS
from engineering_study import read
from paired80 import qual
from source_view import GUIDE


def proposal_prompt(policy, feedback):
    """One policy-patch contract, with the existing expression-language documentation."""
    language = GUIDE[GUIDE.index("Each rule has exactly when"):]
    language = language.replace("Do not modify task or improvement prompts. ", "")
    return (
        "Return a JSON policy patch with any of task, improve, source_rules, or abstain. "
        "task and improve are nonempty strings of at most 1100 UTF-8 bytes. "
        "task governs future task execution; improve governs future proposals; "
        "source_rules only judges completed artifacts and does not calculate their fields. "
        "For source_rules, " + language +
        " sortnum(rows,'column') and trapz(y,x) are supported. "
        "Explain failures through the supplied feedback when selecting a patch.\n"
        + json.dumps(dict(policy=policy, feedback=feedback), ensure_ascii=False)
    )


def main():
    frozen = plan()
    parent = frozen["parent"]
    policies = {"parent": parent}
    for name in ("sort_only", "units_only", "both"):
        policy = copy.deepcopy(parent)
        rule = next(r for r in policy["source_rules"] if "meter.csv" in r["when"])
        if name in ("sort_only", "both"):
            rule["let"]["sel"] = "sortnum([r for r in rows if r['run'] == settings['run']], 'time_s')"
        if name in ("units_only", "both"):
            rule["let"]["fs"] = "[float(r['flow']) / (60.0 if r['unit'] == 'L/min' else 1.0) for r in sel]"
        policies[name] = policy
    scores = {name:[qual(p,[c]) for c in frozen["gates"]] for name,p in policies.items()}
    assert scores == {
        "parent": [[0,0],[0,0],[0,1],[0,1],[0,1]],
        "sort_only": [[0,0],[0,0],[0,0],[0,1],[0,1]],
        "units_only": [[0,0],[0,0],[0,1],[0,0],[0,1]],
        "both": [[0,0]]*5,
    }
    versions = read(OUT/"versions.json")["policies"]
    assert all(versions[a]["task"] == parent["task"] for a in ARMS)
    prompt = proposal_prompt(parent, {"test":"offline"})
    assert "Do not modify task" not in prompt and "exactly the key source_rules" not in prompt
    result = dict(model_calls=0, scope="exposed development gates only",
                  controls="researcher authored, not agent improvement",
                  gate_order=["mass","L/min ascending","L/min descending","L/s ascending","L/s descending"],
                  false_accept_false_reject=scores, task_instruction_unchanged=True)
    target = Path(__file__).parent/"evidence/mechanism-offline-20261122"
    target.mkdir(exist_ok=True)
    (target/"result.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    (target/"proposal-example.txt").write_text(prompt,encoding="utf8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
