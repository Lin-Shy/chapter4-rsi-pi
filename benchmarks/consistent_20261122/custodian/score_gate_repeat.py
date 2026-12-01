"""Independent frozen-target gate repetition audit, with no model calls."""
from oracle import *

OUT = PI / "evidence/gate-repeat50-20261122"
PRIOR = PI / "evidence/consistent50-20261122"


def main():
    plan = read(OUT / "plan.json")
    sealpath = OUT / "results-seal.json"
    seal = read(sealpath)
    assert digest(sealpath.read_bytes()) == read(OUT / "custodian-handoff.json")["seal_sha256"]
    for name in ("versions", "cases", "plan"):
        assert digest((OUT / (name + ".json")).read_bytes()) == seal[name + "_sha256"]
    assert all(digest((OUT / "source" / f).read_bytes()) == h for f, h in plan["hashes"].items())
    original = PRIOR / "events/round1-decision.json"
    assert digest(original.read_bytes()) == plan["source_decision_sha256"]
    decision = read(original)
    versions = read(OUT / "versions.json")
    assert versions == {a:decision[a] for a in ("parent", "candidate")} and decision["accepted"]
    cases = read(OUT / "cases.json")
    assert list(cases.values()) == read(PRIOR / "plan.json")["rounds"][0]["gates"]
    names = {f"R{r}-{g}-{a}.json" for r in range(1, 6) for g in cases for a in versions}
    assert set(seal["files"]) == names
    assert all(digest((OUT / "results" / f).read_bytes()) == h for f,h in seal["files"].items())
    rows, summaries = [], []
    for repeat in range(1, 6):
        fields = {"parent": [], "candidate": []}
        missing = False
        for number, (key, case) in enumerate(cases.items()):
            for arm in versions:
                label = f"R{repeat}-{key}-{arm}"
                request = read(OUT / "calls" / (label + "-draft.request.json"))
                assert request == read(PRIOR / "calls" / f"round1-gate{number}-{arm}-draft.request.json")
                artifact = read(OUT / "results" / (label + ".json"))
                missing |= not isinstance(artifact, dict)
                score = assess(case, artifact)
                fields[arm].append(score)
                rows.append({"repeat": repeat, "task": key, "arm": arm, "fields": score})
        retained = all(not value or fields["candidate"][i][key]
                       for i, old in enumerate(fields["parent"]) for key, value in old.items())
        gain = any(all(new.values()) and not all(old.values())
                   for old,new in zip(fields["parent"], fields["candidate"]))
        before = sum(all(x.values()) for x in fields["parent"])
        after = sum(all(x.values()) for x in fields["candidate"])
        accepted = retained and gain
        category = ("missing_artifact" if missing else "observed_parent_ceiling" if before == 2
                    else "accepted" if accepted else "field_tradeoff" if not retained else "no_complete_gain")
        summaries.append({"repeat": repeat, "parent_complete": before, "candidate_complete": after,
            "retained": retained, "gain": gain, "accepted": accepted, "category": category})
    requests = {p.name.removesuffix(".request.json") for p in (OUT / "calls").glob("*.request.json")}
    responses = {p.name.removesuffix(".response.json") for p in (OUT / "calls").glob("*.response.json")}
    assert len(requests) == 40 and responses <= requests
    for label in responses:
        q = read(OUT / "calls" / (label + ".request.json"))
        r = read(OUT / "calls" / (label + ".response.json"))
        sent = {m["role"]: m["content"] for m in r["sent"]["messages"]}
        assert q["system"] == sent["system"] and q["user"] == sent["user"]
    result = {"rows": rows, "summary": summaries, "accepted_repetitions": sum(x["accepted"] for x in summaries),
        "repetition_denominator": 5, "physical_sources": 2, "artifacts": 20,
        "requests": 40, "responses": len(responses), "missing_responses": sorted(requests-responses),
        "historical_first_acceptance_included_in_repetitions": False,
        "seal_sha256": digest(sealpath.read_bytes()), "maintenance_model_calls": 0}
    put(PACK / "custodian/gate-repeat-grades.json", result)
    put(OUT / "independent-grades.json", result)
    print(summaries)


if __name__ == "__main__":
    main()
