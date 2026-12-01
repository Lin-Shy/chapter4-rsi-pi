"""Score every candidate, including rejected candidates, against its actual parent."""
from handoff import *
import sys


def main():
    v = vault()
    tasks, cases = v["public"]["tasks"], v["public"]["cases"]
    pin = read(PACK / "custodian/lock-pin.json")
    versions = read(OUT / "versions.json")
    hand = read(OUT / "custodian-handoff.json")
    sealpath = OUT / "improver-results-seal.json"
    assert digest((OUT / "versions.json").read_bytes()) == pin["versions_sha256"]
    assert digest(sealpath.read_bytes()) == hand["seal_sha256"]
    seal = read(sealpath)
    assert seal["versions_sha256"] == hand["versions_sha256"] == pin["versions_sha256"]
    assert set(seal["files"]) == {f"{t}-{a}.json" for t in tasks for a in ARMS} | {a+"-decisions.json" for a in ARMS}
    for kind in ("tasks", "cases"):
        path = OUT / "improver-public" / (kind + ".json")
        assert read(path) == v["public"][kind] and digest(path.read_bytes()) == seal[kind+"_sha256"]
    root = OUT / "improver-results"
    assert all(digest((root/f).read_bytes()) == h for f,h in seal["files"].items())
    sys.path.insert(0, str(PI))
    sys.path.insert(0, str(OUT / "source"))
    from source_view import review
    groups = {}
    for arm in ARMS:
        pred = read(root / (arm+"-decisions.json"))
        assert set(pred) == set(cases) and all(type(x) is bool for x in pred.values())
        for key, case in cases.items():
            assert pred[key] == review(case, versions["policies"][arm])["passed"]
        fields = {key:assess(case, read(root/f"{key}-{arm}.json")) for key,case in tasks.items()}
        groups[arm] = {"task_fields":fields, "task_passes":sum(all(x.values()) for x in fields.values()),
            "denominator":8, "qualification":{k:{"correct":v["labels"][k]["correct"],"accepted":p} for k,p in pred.items()}}
    comparisons = {}
    for arm, line in read(PACK / "custodian/lineage.json").items():
        parent = line["actual_parent"]
        pairs = {}
        for task in tasks:
            pairs[task] = {"family":v["families"][task],
                "parent_pass":all(groups[parent]["task_fields"][task].values()),
                "candidate_pass":all(groups[arm]["task_fields"][task].values())}
        comparisons[arm] = {**line, "candidate_passes":groups[arm]["task_passes"],
            "parent_passes":groups[parent]["task_passes"],
            "independent_delta":groups[arm]["task_passes"]-groups[parent]["task_passes"], "per_source":pairs}
    result = {"groups":groups, "candidate_comparisons":comparisons, "families":v["families"],
        "deployed":versions["deployed"], "physical_sources":8, "task_deliveries":40,
        "qualification_judgments":80, "lock_sha256":pin["versions_sha256"], "seal_sha256":hand["seal_sha256"]}
    result["experience_pairs"] = {
        str(n): {"early_passes": groups[f"early{n}"]["task_passes"],
                 "later_passes": groups[f"later{n}"]["task_passes"],
                 "later_minus_early": groups[f"later{n}"]["task_passes"] - groups[f"early{n}"]["task_passes"]}
        for n in (1, 2)}
    put(PACK / "custodian/independent-grades.json", result)
    put(OUT / "independent-grades.json", result)
    print({a:g["task_passes"] for a,g in groups.items()})


if __name__ == "__main__":
    main()
