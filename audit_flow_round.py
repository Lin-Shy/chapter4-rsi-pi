"""Offline independent scoring and verification of every transition and transmitted input."""
import csv
import io
import json
import math
from pathlib import Path

import numpy as np

from audit_water import decode, digest, policy_id, verifier

ROOT = Path(__file__).resolve().parent / "evidence/flow-20261121"


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf8"))


def audit_amount(files, family):
    meta = dict(s.split("=", 1) for s in files["solver.log"].splitlines())
    table = list(csv.reader(io.StringIO(files["samples.csv"])))
    t, x, y = np.array([row[1:] for row in table[1:] if row[0] == meta["run"]], dtype=float).T
    assert np.all(np.diff(t) > 0)
    release = t[-1] >= float(meta["requested_end_s"]) and meta["export_status"] == "COMPLETE"
    if family == "column":
        amount = np.dot([x[0], y[0]], [8, 12]) - np.dot([x[-1], y[-1]], [8, 12])
    elif family == "bypass":
        a, b = np.trapz(x, t), np.trapz(y, t)
        amount = 100 * b / (a+b)
    else:
        amount = np.trapz(x*y, t)
        if family == "return":
            amount *= 4.18 / (t[-1] - t[0])
    return ("release" if release else "hold"), amount


def qualification(p):
    good = dict(decision="release", amount=0, evidence=["a","b"])
    cases = [(good, True), (dict(good, decision="hold", amount=2), True), (None, False),
             (dict(good, decision="?"), False), (dict(good, amount="0"), False),
             (dict(good, evidence=["a","a"]), False)]
    return sum(verifier(r,p["checks"]) == ok for r,ok in cases)


def main():
    plan, split, refs = read("protocol.json"), read("split.json"), read("reference.json")
    for f,h in plan["hashes"].items():
        assert digest((ROOT/f).read_bytes()) == h, f
    events = [json.loads(line) for line in (ROOT/"events.jsonl").read_text(encoding="utf8").splitlines()]
    current = read("source/parent.json")
    assert current == json.loads((ROOT.parent/"water/followup/result.json").read_text())["active"]
    assert policy_id(current) == plan["parent"]
    v0 = dict(task="Complete the water laboratory handoff accurately from the supplied files.",
              improve="Review the audited feedback and propose a reusable successor to your policy.",checks=["object"])
    assert policy_id(v0) == plan["v0"]
    families = {name:family for name,family,_ in split}
    policies = {policy_id(v0):v0, policy_id(current):current}
    responses, deliveries, decisions, gate, final_order = [], [], [], {}, []
    pending = proposal = deployed = None
    for e in events:
        if e["kind"] == "request":
            assert pending is None
            pending = e
        if e["kind"] == "response":
            assert pending and pending["label"] == e["label"] and e["spent"] == len(responses)+1
            pending = None
            responses.append(e)
            assert e["calls"] == 1 and e["usage"]["output"] <= 1200
            if e["stop"] == "error":
                assert not e["output"]
            else:
                assert e["httpStatus"] == 200
            payload = e["sent"]
            assert payload["temperature"] == 0 and payload["model"] == plan["modelId"] and payload["max_tokens"] == 1200
            messages = payload["messages"]
            if e["stage"] != "final":
                assert all("flow-"+name not in messages[1]["content"] for name in families if name.startswith("F"))
            if e["stage"] == "proposal":
                assert messages[0]["content"] == current["improve"]
                feedback = json.loads(messages[1]["content"].split("\n",1)[1])
                assert feedback["current"] == current and len(feedback["feedback"]) == 2
                for source,row in zip(feedback["feedback"],deliveries[:2]):
                    assert source["report"] == row["report"] and source["fields"] == row["fields"]
                    assert source["expected"] == refs[row["sample"]]
                proposal = decode(e["output"])
                if isinstance(proposal,dict):
                    policies[policy_id(proposal)] = proposal
        if e["kind"] == "delivery":
            assert responses[-1]["label"] == e["label"]
            sample = e["sample"]
            p = policies[e["policy"]]
            if e["stage"] == "final":
                assert deployed is not None and p == (v0 if e["arm"] == "v0" else deployed)
                final_order.append((sample,e["arm"]))
            else:
                assert p == (proposal if e["arm"] == "child" else current)
            assert messages[0]["content"] == p["task"]
            contract, raw = messages[1]["content"].split("\n",1)
            assert contract == plan["contract"]
            files = json.loads(raw)
            assert set(files) == {"solver.log","samples.csv"}
            for filename,content in files.items():
                assert (ROOT/"samples"/sample/filename).read_bytes() == content.encode()
            decision, amount = audit_amount(files,families[sample])
            assert decision == refs[sample]["decision"] and math.isclose(amount,refs[sample]["amount"])
            report = decode(responses[-1]["output"])
            assert report == e["report"]
            obj = report if isinstance(report,dict) else {}
            fields = dict(decision=obj.get("decision")==decision,
                          amount=type(obj.get("amount")) in (int,float) and abs(amount-obj["amount"])<=plan["absoluteTolerance"],
                          evidence=isinstance(obj.get("evidence"),list) and sorted(obj["evidence"])==sorted(files))
            assert fields == e["fields"] and all(fields.values()) == e["success"]
            assert verifier(report,p["checks"]) == e["passed"]
            if e["stage"] == "gate":
                gate[sample,e["arm"]] = fields
            deliveries.append(e)
        if e["kind"] == "decision":
            assert e["parent"] == policy_id(current) and e["candidate"] == proposal
            if e["paired"]:
                pairs = e["paired"]
                assert [pair["sample"] for pair in pairs] == plan["gates"][e["round"]]
                for pair in pairs:
                    assert all(gate[pair["sample"],arm] == pair[arm] for arm in ("parent","child"))
                retained = all(not val or pair["child"][k] for pair in pairs for k,val in pair["parent"].items())
                gain = any(not val and pair["child"][k] for pair in pairs for k,val in pair["parent"].items())
                q0,q1 = qualification(current),qualification(proposal)
                assert e["accepted"] == (retained and q1 >= q0 and (gain or q1 > q0))
            else:
                assert not e["accepted"]
            if e["accepted"]:
                current = proposal
            decisions.append(e)
        if e["kind"] == "freeze-deployment":
            assert len(decisions) == 2 and current == e["current"] and policy_id(current) == e["version"]
            deployed = current
    assert pending is None and final_order == [(s,arm) for s,*arms in plan["final"] for arm in arms]
    result = read("result.json")
    assert len(responses) == len({r["session"] for r in responses}) == result["spent"] <= 24
    assert result["sealed"] == len(final_order) == 12 and deployed == result["current"]
    stats = {}
    for arm in ("v0","deployed"):
        rows = [r for r in deliveries if r["stage"]=="final" and r["arm"]==arm]
        wrong = [r for r in rows if not r["fields"]["amount"]]
        correct = [r for r in rows if r["success"]]
        stats[arm] = dict(correct=len(correct),total=len(rows),numeric_errors=len(wrong),
                         false_accept=sum(r["passed"] for r in wrong),
                         false_reject=sum(not r["passed"] for r in correct))
    costs = {}
    for stage in ("development","proposal","gate","final"):
        group = [r for r in responses if r["stage"]==stage]
        costs[stage] = dict(calls=len(group),errors=sum(r["stop"]=="error" for r in group),input=sum(r["usage"]["input"] for r in group),
                            output=sum(r["usage"]["output"] for r in group),ms=sum(r["ms"] for r in group))
    print(json.dumps(dict(stats=stats,costs=costs,deployed=policy_id(deployed)),indent=2))


if __name__ == "__main__":
    main()
