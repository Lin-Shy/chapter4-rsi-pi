"""Verify sequential lineage and publish the committed suite after locking."""
import os
import tempfile
from oracle import *

OUT = PI / "evidence/consistent50-20261122"
ARMS = ("previous", "fixed", "evolved")

def validate_suite(v):
    tasks = v["public"]["tasks"]
    for role, key in v["roles"].items():
        expected = (Fraction(29, 10), "release") if role == "mass" else (Fraction(50193, 2500), "hold")
        assert reference(tasks[key]) == expected
    for key, case in v["public"]["cases"].items():
        assert all(assess(case, case["raw"]["artifact"]).values()) == v["labels"][key]["correct"]
    a, o, u = [tasks[v["roles"][role]] for role in ("anchor", "order", "unit")]
    assert sorted(points(a)) == sorted(points(o)) == sorted(points(u))
    assert a["settings"] == o["settings"] == u["settings"]
    assert a["contract"] == o["contract"] == u["contract"]

def main():
    v = vault()
    validate_suite(v)
    plan = read(OUT / "plan.json")
    versions = read(OUT / "versions.json")
    pin = digest((OUT / "versions.json").read_bytes())
    assert pin == read(OUT / "lock-digest.json")["sha256"]
    assert set(versions["policies"]) == set(ARMS)
    assert plan["expected_package"] == PACK.name and plan["expected_tasks"] == 4 and plan["expected_cases"] == 8
    assert all(digest((OUT / "source" / name).read_bytes()) == h for name, h in plan["hashes"].items())
    active = plan["parent"]
    assert versions["policies"]["previous"] == versions["policies"]["fixed"] == active
    for number in (1, 2):
        decision = read(OUT / "events" / f"round{number}-decision.json")
        assert decision["parent"] == active
        if decision["accepted"]:
            assert decision["retained"] and decision["gain"]
            active = decision["candidate"]
    assert versions["policies"]["evolved"] == active
    put(PACK / "custodian/lock-pin.json", dict(versions_sha256=pin))
    dest = OUT / "consistent-public"
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            stage = Path(tmp) / "inputs"
            stage.mkdir()
            for key, value in v["public"].items():
                put(stage / (key + ".json"), value)
            os.rename(stage, dest)
    assert all(read(dest / (key + ".json")) == value for key, value in v["public"].items())
    put(OUT / "handoff.json", dict(lock_sha256=pin, commitment_sha256=digest(canon(v["public"])),
        tasks=4, cases=8, arms=3, expected_deliveries=12, expected_judgments=24))
    print("Released committed inputs after verifying both sequential decisions.")

if __name__ == "__main__":
    main()
