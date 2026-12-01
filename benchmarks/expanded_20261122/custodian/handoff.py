"""Release all committed sources only to the two previously locked policies."""
import os
import tempfile
from oracle import *

OUT = PI / "evidence/expanded100-20261122"
ARMS = ("fixed", "evolved")


def validate(v):
    assert len(v["public"]["tasks"]) == 20 and len(v["public"]["cases"]) == 40
    assert list(v["families"].values()).count("mass") == 10
    assert list(v["families"].values()).count("flow") == 10
    for key, case in v["public"]["cases"].items():
        assert all(assess(case, case["raw"]["artifact"]).values()) == v["labels"][key]["correct"]


def main():
    v = vault()
    validate(v)
    plan = read(OUT / "plan.json")
    versions = read(OUT / "versions.json")
    lock = digest((OUT / "versions.json").read_bytes())
    assert lock == read(OUT / "lock-digest.json")["sha256"]
    prior = PI / "evidence/consistent50-20261122/versions.json"
    assert digest(prior.read_bytes()) == plan["prior_sha256"]
    assert versions["policies"] == {a: read(prior)["policies"][a] for a in ARMS}
    assert all(digest((OUT / "source" / name).read_bytes()) == h for name, h in plan["hashes"].items())
    assert plan["limit"] == 100 and plan["initial_requests"] == 80
    put(PACK / "custodian/lock-pin.json", {"versions_sha256": lock, "plan_sha256": digest((OUT / "plan.json").read_bytes())})
    dest = OUT / "expanded-public"
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            stage = Path(tmp) / "inputs"
            stage.mkdir()
            for key, value in v["public"].items():
                put(stage / (key + ".json"), value)
            os.rename(stage, dest)
    assert all(read(dest / (k + ".json")) == x for k, x in v["public"].items())
    put(OUT / "handoff.json", {"lock_sha256": lock, "commitment_sha256": digest(canon(v["public"])),
        "tasks": 20, "cases": 40, "expected_deliveries": 40, "expected_judgments": 80, "physical_sources": 20})
    print("Released all 20 sources after verifying frozen policy identities.")


if __name__ == "__main__":
    main()
