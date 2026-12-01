"""Independent per-source scoring and paired counts after whole-batch sealing."""
from handoff import *
import sys
OUT = PI / "evidence/repeat100-20261122"


def main():
    v = vault()
    validate(v)
    pin = read(PACK / "custodian/repeat-lock-pin.json")
    versions = read(OUT / "versions.json")
    assert digest((OUT / "versions.json").read_bytes()) == pin["versions_sha256"]
    hand = read(OUT / "custodian-handoff.json")
    sealpath = OUT / "repeat-results-seal.json"
    assert digest(sealpath.read_bytes()) == hand["seal_sha256"]
    seal = read(sealpath)
    assert seal["versions_sha256"] == hand["versions_sha256"] == pin["versions_sha256"]
    tasks, cases = v["public"]["tasks"], v["public"]["cases"]
    assert set(seal["files"]) == {f"{t}-{a}.json" for t in tasks for a in ARMS} | {a+"-decisions.json" for a in ARMS}
    for kind in ("tasks", "cases"):
        path = OUT / "repeat-public" / (kind + ".json")
        assert read(path) == v["public"][kind]
        assert digest(path.read_bytes()) == seal[kind + "_sha256"]
    root = OUT / "repeat-results"
    assert all(digest((root / f).read_bytes()) == h for f, h in seal["files"].items())
    sys.path.insert(0, str(PI))
    sys.path.insert(0, str(OUT / "source"))
    from source_view import review
    groups = {}
    per_source = {key: {"family": v["families"][key], "arms": {}} for key in tasks}
    for arm in ARMS:
        decisions = read(root / (arm + "-decisions.json"))
        assert set(decisions) == set(cases) and all(type(x) is bool for x in decisions.values())
        qualification = {}
        for key, case in cases.items():
            assert review(case, versions["policies"][arm])["passed"] == decisions[key]
            truth = all(assess(case, case["raw"]["artifact"]).values())
            assert truth == v["labels"][key]["correct"]
            qualification[key] = {"family": v["labels"][key]["family"], "task": v["labels"][key]["task"],
                                  "correct": truth, "accepted": decisions[key]}
        for key, case in tasks.items():
            fields = assess(case, read(root / f"{key}-{arm}.json"))
            per_source[key]["arms"][arm] = {"fields": fields, "passed": all(fields.values())}
        families = {}
        for family in ("mass", "flow"):
            selected = [r["arms"][arm] for r in per_source.values() if r["family"] == family]
            families[family] = {"denominator": 10, "passed": sum(r["passed"] for r in selected),
                "fields": {k: sum(r["fields"][k] for r in selected) for k in ("amount", "decision", "evidence")}}
        groups[arm] = {"task_passes": sum(r["arms"][arm]["passed"] for r in per_source.values()),
                       "denominator": 20, "families": families, "qualification": qualification,
                       "task_fields": {key: row["arms"][arm]["fields"] for key, row in per_source.items()}}
    paired = {}
    for family in ("all", "mass", "flow"):
        counts = {"both_pass": 0, "fixed_only": 0, "evolved_only": 0, "both_fail": 0}
        for row in per_source.values():
            if family != "all" and row["family"] != family:
                continue
            a, b = [row["arms"][arm]["passed"] for arm in ARMS]
            key = "both_pass" if a and b else "fixed_only" if a else "evolved_only" if b else "both_fail"
            counts[key] += 1
        paired[family] = counts
    result = {"groups": groups, "per_source": per_source, "paired": paired, "physical_sources": 20,
              "task_deliveries": 40, "qualification_judgments": 80, "lock_sha256": pin["versions_sha256"],
              "seal_sha256": hand["seal_sha256"]}
    put(PACK / "custodian/repeat-grades.json", result)
    put(OUT / "independent-grades.json", result)
    print({a: groups[a]["task_passes"] for a in ARMS})


if __name__ == "__main__":
    main()
