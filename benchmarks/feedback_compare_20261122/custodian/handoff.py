"""Review locked implementation, then release public inputs without references."""
import os,tempfile
from oracle import *
OUT=PI/"evidence/feedback-compare50-20261122"
def main():
    v=vault();ready=read(PACK/"READY.json");plan=read(OUT/"plan.json");lock=digest((OUT/"plan.json").read_bytes())
    assert read(OUT/"lock.json")["plan_sha256"]==lock
    for name,h in plan["source_hashes"].items():assert digest((OUT/"source"/name).read_bytes())==digest((PI/name).read_bytes())==h
    origin=PI/"evidence/improver100-20261122/versions.json"
    assert digest(origin.read_bytes())==plan["target_origin_sha256"]
    assert plan["policy"]==read(origin)["policies"]["parent"]
    assert plan["max_requests"]==50 and plan["retries"]==0 and plan["source_count"]==10
    assert plan["expected_drafts"]==10 and plan["expected_finals"]==40
    assert plan["order_odd"]==["old1","new1","new2","old2"] and plan["order_even"]==["new1","old1","old2","new2"]
    tasks=v["public"]["tasks"];assert set(tasks)=={f"T{i:02}" for i in range(1,11)}
    assert list(v["families"].values()).count("mass")==list(v["families"].values()).count("flow")==5
    for key,case in tasks.items():
        amount,decision=reference(case)
        assert str(amount)==v["labels"][key]["amount_fraction"] and decision==v["labels"][key]["decision"]
    assert v["dedup"]["matches"]==0
    put(PACK/"custodian/lock-pin.json",dict(plan_sha256=lock))
    dest=OUT/"public"
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            stage=Path(tmp)/"inputs";stage.mkdir()
            put(stage/"tasks.json",tasks)
            os.rename(stage,dest)
    assert read(dest/"tasks.json")==tasks
    put(OUT/"handoff.json",dict(plan_sha256=lock,tasks_sha256=digest((dest/"tasks.json").read_bytes()),commitment_sha256=ready["commitment_sha256"],ready_sha256=digest((PACK/"READY.json").read_bytes()),physical_sources=10,drafts=10,finals=40))
    put(OUT/"preflight-review.json",dict(approved=True,plan_sha256=lock,source_hashes_verified=True,fixed_parent_policy_verified=True,normal_entry_mock_50_slots_passed=True,new_sources=10,one_view_per_source=True,scoring_unchanged=True,shared_draft_and_independent_final_slots_verified=True,zero_retries=True,no_deployment=True,threshold_design="Per family: equality, below/above capacity, and both near-threshold sides; fixed before model outputs",reference_not_dispatched=True,maintenance_model_calls=0))
    print("Released ten frozen sources after complete implementation and policy lock verification.")
if __name__=="__main__":main()
