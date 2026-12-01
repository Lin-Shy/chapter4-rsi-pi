"""Release all new sources after checking the locked I-only proposal contrast."""
import os
import tempfile
from oracle import *
OUT = PI / "evidence/improver100-20261122"
ARMS = ("parent", "early1", "later1", "early2", "later2")

def main():
    v = vault()
    assert len(v["public"]["tasks"]) == 8 and len(v["public"]["cases"]) == 16
    for key, case in v["public"]["cases"].items():
        assert all(assess(case, case["raw"]["artifact"]).values()) == v["labels"][key]["correct"]
    plan, versions = read(OUT / "plan.json"), read(OUT / "versions.json")
    lock = digest((OUT / "versions.json").read_bytes())
    assert lock == read(OUT / "lock-digest.json")["sha256"]
    assert set(versions["policies"]) == set(ARMS)
    assert all(digest((OUT / "source" / k).read_bytes()) == h for k,h in plan["hashes"].items())
    early_path = PI / "evidence/water/followup/result.json"
    later_path = PI / "evidence/replay50-20261122/versions.json"
    assert digest(early_path.read_bytes()) == plan["donor_sources"]["early_sha256"]
    assert digest(later_path.read_bytes()) == plan["donor_sources"]["later_sha256"]
    assert plan["donors"]["early"] == read(early_path)["active"]["improve"]
    assert plan["target"] == read(later_path)["policies"]["R2"] == versions["policies"]["parent"]
    assert plan["donors"]["later"] == plan["target"]["improve"]
    lineage = {}
    for n in (1,2):
        a,b = [read(OUT / f"{d}{n}/calls/{d}{n}-proposal.request.json") for d in ("early","later")]
        assert a["user"] == b["user"]
        assert a["system"] == plan["donors"]["early"] and b["system"] == plan["donors"]["later"]
        probe = plan["probes"][n-1]
        assert probe["case"] == read(PI / "evidence/loopfix50-20261122/plan.json")["rounds"][n-1]["current"]
        assert probe["execution"] == read(PI / f"evidence/loopfix50-20261122/events/round{n}-current.json")
        for donor in ("early","later"):
            arm = donor + str(n)
            child = versions["policies"][arm]
            assert {k:x for k,x in child.items() if k != "task"} == {k:x for k,x in plan["target"].items() if k != "task"}
            assert versions["deployed"][arm] == "parent"
            proposal = read(OUT / arm / "proposal.json")
            lineage[arm] = dict(actual_parent="parent", donor=donor, experience=n,
                proposal_valid=proposal["valid"], task_changed=child["task"] != plan["target"]["task"],
                acceptance_not_tested=True, deployed=False)
    put(PACK / "custodian/lineage.json", lineage)
    put(PACK / "custodian/isolation-audit.json", dict(frozen_sources_verified=True, donor_provenance_verified=True,
        same_user_prompt_within_each_experience=True, only_system_I_changed=True,
        task_only_successors=True, all_four_locked_for_evaluation=True, maintenance_model_calls=0))
    put(PACK / "custodian/lock-pin.json", {"versions_sha256":lock})
    dest = OUT / "improver-public"
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            stage = Path(tmp) / "inputs"
            stage.mkdir()
            for key,value in v["public"].items():
                put(stage / (key + ".json"), value)
            os.rename(stage,dest)
    assert all(read(dest / (k + ".json")) == x for k,x in v["public"].items())
    put(OUT / "handoff.json", dict(lock_sha256=lock,commitment_sha256=digest(canon(v["public"])),
        tasks=8,cases=16,physical_sources=8,expected_deliveries=40,expected_judgments=80))
    print("Released all eight new sources and sixteen cases after I isolation/provenance checks.")

if __name__ == "__main__":
    main()
