"""Validate both trajectories and all candidates before releasing the full set."""
import os
import tempfile
from oracle import *

OUT = PI / "evidence/trajectories100-20261122"
ARMS = ("parent", "A1", "A2", "B1", "B2")


def main():
    v = vault()
    assert len(v["public"]["tasks"]) == 4 and len(v["public"]["cases"]) == 8
    for key, case in v["public"]["cases"].items():
        assert all(assess(case, case["raw"]["artifact"]).values()) == v["labels"][key]["correct"]
    plan, versions = read(OUT / "plan.json"), read(OUT / "versions.json")
    lock = digest((OUT / "versions.json").read_bytes())
    assert lock == read(OUT / "lock-digest.json")["sha256"]
    assert set(versions["policies"]) == set(ARMS)
    assert all(digest((OUT / "source" / k).read_bytes()) == h for k, h in plan["hashes"].items())
    assert versions["policies"]["parent"] == plan["parent"]
    lineage = {}
    for track in ("A", "B"):
        active, parent_id = plan["parent"], "parent"
        for number, block in enumerate(plan["rounds"], 1):
            arm = track + str(number)
            d = read(OUT / "events" / f"{track}-round{number}-decision.json")
            assert d["parent"] == active and d["candidate"] == versions["policies"][arm]
            assert {k:x for k,x in d["candidate"].items() if k != "task"} == {k:x for k,x in active.items() if k != "task"}
            gates = []
            for j, case in enumerate(block["gates"]):
                pair = {}
                for role in ("parent", "candidate"):
                    e = read(OUT / "events" / f"{track}-round{number}-gate{j}-{role}.json")
                    pair[role] = assess(case, e["artifact"])
                    assert pair[role] == e["fields"]
                gates.append(pair)
            retained = all(not value or p["candidate"][k] for p in gates for k, value in p["parent"].items())
            gain = any(all(p["candidate"].values()) and not all(p["parent"].values()) for p in gates)
            assert retained == d["retained"] and gain == d["gain"]
            lineage[arm] = {"actual_parent": parent_id, "accepted": d["accepted"],
                "retained": retained, "gain": gain,
                "development_passes": {r:sum(all(p[r].values()) for p in gates) for r in ("parent", "candidate")}}
            if d["accepted"]:
                assert retained and gain and d["candidate"] != active and not d["issues"]
                active, parent_id = d["candidate"], arm
            assert versions["deployed"][arm] == parent_id
    put(PACK / "custodian/lineage.json", lineage)
    put(PACK / "custodian/lock-pin.json", {"versions_sha256": lock})
    dest = OUT / "trajectories-public"
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            stage = Path(tmp) / "inputs"
            stage.mkdir()
            for key, value in v["public"].items():
                put(stage / (key + ".json"), value)
            os.rename(stage, dest)
    assert all(read(dest / (k + ".json")) == x for k, x in v["public"].items())
    put(OUT / "handoff.json", {"lock_sha256":lock, "commitment_sha256":digest(canon(v["public"])),
        "tasks":4, "cases":8, "physical_sources":4, "expected_deliveries":20, "expected_judgments":40})
    print("Released four new sources after verifying all candidates and actual parents.")


if __name__ == "__main__":
    main()
