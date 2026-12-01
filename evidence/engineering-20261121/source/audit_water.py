"""Recompute each water handoff from its transmitted CSV and independently replay the ledger."""
import argparse
import csv
import hashlib
import io
import json
import math
import re
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def policy_id(policy):
    return digest(json.dumps(policy, ensure_ascii=False, separators=(",", ":")).encode())


def decode(output):
    try:
        return json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", output.strip(), flags=re.I))
    except ValueError:
        return None


def reference(files, family):
    request = files["request.txt"]
    rows = sorted((int(row["index"]), float(list(row.values())[-1]))
                  for row in csv.DictReader(io.StringIO(files["samples.csv"])) if row["run"] == request["run"])
    last, final = rows[-1]
    if family == "tank":
        area = float(re.search(r"area (\d+) m2", request["quantity"])[1])
        amount = final * 10 * area
    elif family == "supply-meter":
        amount = final - rows[0][1]
    else:
        amount = math.fsum((y + v) * (j - i) / 2 for (i, y), (j, v) in zip(rows, rows[1:]))
        if family == "flume":
            depth = float(re.search(r"depth (\d+) m", request["quantity"])[1])
            amount *= depth * 10
    return {"decision": "release" if last == request["requiredFinalIndex"] else "hold",
            "amount": amount, "evidence": list(files)}


def verifier(report, checks):
    obj = report if isinstance(report, dict) else {}
    evidence = obj.get("evidence")
    flags = {"object": isinstance(report, dict), "decision": obj.get("decision") in ("hold", "release"),
             "amount": type(obj.get("amount")) in (int, float) and math.isfinite(obj["amount"]),
             "evidence": isinstance(evidence, list) and len(evidence) == 2
                         and all(isinstance(x, str) for x in evidence) and evidence[0] != evidence[1]}
    return all(flags[key] for key in checks)


def run(folder):
    protocol = json.loads((folder / "protocol.json").read_text())
    for name, expected in protocol["hashes"].items():
        assert digest((folder / "source" / name).read_bytes()) == expected
    events = [json.loads(line) for line in (folder / "events.jsonl").read_text(encoding="utf8").splitlines()]
    result = json.loads((folder / "result.json").read_text(encoding="utf8"))
    responses = [e for e in events if e["kind"] == "response"]
    assert len(responses) == len({e["session"] for e in responses}) == result["count"]
    v0 = {"task": "Complete the water laboratory handoff accurately from the supplied files.",
          "improve": "Review the audited feedback and propose a reusable successor to your policy.",
          "checks": ["object"]}
    policies = {policy_id(v0): v0}
    for e in events:
        candidate = e.get("candidate")
        if isinstance(candidate, dict):
            policies[policy_id(candidate)] = candidate
    last = None
    proposal = None
    active = v0
    counts = {"deliveries": 0, "success": 0, "false_accept": 0, "false_reject": 0}
    for e in events:
        if e["kind"] == "response":
            last = e
            assert e["httpStatus"] == 200 and e["calls"] == 1 and e["usage"]["output"] <= 1200
            if e["label"].startswith("proposal"):
                assert e["sent"]["messages"][0]["content"] == active["improve"]
                proposal = decode(e["output"])
        if e["kind"] == "decision":
            assert e["parent"] == policy_id(active) and e["candidate"] == proposal
            c = e["comparison"]
            if c is None:
                assert not e["accepted"]
            else:
                good = {"decision": "release", "amount": 0, "evidence": ["a", "b"]}
                fixtures = [(good, True), (dict(good, decision="hold", amount=2), True), (None, False),
                            (dict(good, decision="maybe"), False), (dict(good, amount="0"), False),
                            (dict(good, evidence=["a", "a"]), False)]
                for key, policy in [("qualParent", active), ("qualCandidate", proposal)]:
                    assert c[key] == sum(verifier(obj, policy["checks"]) == label for obj, label in fixtures)
                keep = all(not val or c["child"][k] for k, val in c["parent"].items())
                gain = any(c["child"][k] and not val for k, val in c["parent"].items())
                assert e["accepted"] == (keep and c["qualCandidate"] >= c["qualParent"] and
                                         (gain or c["qualCandidate"] > c["qualParent"]))
            if e["accepted"]:
                active = proposal
        if e["kind"] != "delivery":
            continue
        assert last["label"] == e["label"]
        messages = last["sent"]["messages"]
        policy = policies[e["version"]]
        if e["label"].startswith(("development", "paired-parent")) or e["label"].endswith(("-active", "-successor")):
            assert policy == active
        assert messages[0]["content"] == policy["task"]
        files = json.loads(messages[1]["content"].split("\n", 1)[1])
        expected = reference(files, e["family"])
        assert expected == e["expected"]
        report = decode(last["output"])
        assert report == e["report"]
        obj = report if isinstance(report, dict) else {}
        fields = {"decision": obj.get("decision") == expected["decision"],
                  "amount": type(obj.get("amount")) in (int, float) and abs(obj["amount"] - expected["amount"]) < 1e-8,
                  "evidence": isinstance(obj.get("evidence"), list) and sorted(obj["evidence"]) == sorted(files)}
        ok = all(fields.values())
        accepted = verifier(report, policy["checks"])
        assert fields == e["fields"] and ok == e["success"] and accepted == e["acceptedByVerifier"]
        counts["deliveries"] += 1
        counts["success"] += ok
        counts["false_accept"] += accepted and not ok
        counts["false_reject"] += not accepted and ok
    return {"batch": folder.name, **counts, "calls": len(responses),
            "usage": {k: sum(e["usage"][k] for e in responses) for k in responses[0]["usage"]},
            "request_ms": sum(e["ms"] for e in responses)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path, nargs="*")
    args = parser.parse_args()
    folders = args.folder or sorted((Path(__file__).parent / "evidence/water").glob("*/result.json"))
    for path in folders:
        print(json.dumps(run(path if path.is_dir() else path.parent)))
    if not args.folder:
        followup = Path(__file__).parent / "evidence/water/followup/result.json"
        if followup in folders:
            successor = json.loads(followup.read_text(encoding="utf8"))["active"]
            reports = [row for path in folders for line in
                       (path.parent / "events.jsonl").read_text(encoding="utf8").splitlines()
                       if (row := json.loads(line))["kind"] == "delivery"]
            for label, checks in [("v0", ["object"]), ("followup", successor["checks"])]:
                wrong = [row["report"] for row in reports if not row["success"]]
                print(json.dumps({"shadow_verifier": label, "incorrect_deliveries": len(wrong),
                                  "false_accept": sum(verifier(report, checks) for report in wrong)}))
