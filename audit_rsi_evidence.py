"""Offline synthesis of version acceptance, measurement repeatability, and exposure."""
import json
from pathlib import Path
from engineering_study import read,sha,policy_id
from paired_slot_host import store_new

HOME=Path(__file__).resolve().parent


def main():
    learning=HOME/"evidence/consistent50-20261122"
    first,second=[read(learning/"events"/f"round{n}-decision.json") for n in (1,2)]
    assert first["accepted"] and not second["accepted"]
    assert second["parent"]==first["candidate"]
    versions=read(learning/"versions.json")["policies"]
    assert versions["evolved"]==first["candidate"]
    changed=[k for k in versions["fixed"] if versions["fixed"][k]!=versions["evolved"][k]]
    assert changed==["task"]
    gate_counts=[]
    for n in (1,2):
        gate_counts.append({arm:sum(read(learning/"events"/f"round{n}-gate{j}-{arm}.json")["success"]
                                   for j in (0,1)) for arm in ("parent","candidate")})
    waves=[]
    references={}
    for name in ("expanded100-20261122","repeat100-20261122"):
        root=HOME/"evidence"/name
        grade=read(root/"independent-grades.json")
        assert grade["lock_sha256"]==sha(root/"versions.json")
        assert read(root/"versions.json")["policies"]=={k:versions[k] for k in ("fixed","evolved")}
        waves.append({arm:{key:all(fields.values()) for key,fields in grade["groups"][arm]["task_fields"].items()}
                      for arm in ("fixed","evolved")})
        references[name]=dict(versions_sha256=sha(root/"versions.json"),
                              grades_sha256=sha(root/"independent-grades.json"))
    assert all(len(w[a])==20 for w in waves for a in ("fixed","evolved"))
    assert set(waves[0]["fixed"])==set(waves[1]["fixed"])
    flips={a:sum(waves[0][a][k]!=waves[1][a][k] for k in waves[0][a]) for a in ("fixed","evolved")}
    counts=[{a:sum(w[a].values()) for a in w} for w in waves]
    assert counts==[dict(fixed=16,evolved=17),dict(fixed=14,evolved=13)]
    assert flips==dict(fixed=4,evolved=6)
    result=dict(model_calls=0,accepted_rounds=[True,False],changed_policy_fields=changed,
                gate_complete_counts=gate_counts,gate_denominator_per_round=2,
                wave_complete_counts=counts,physical_sources=20,source_wave_positions=40,
                status_flips=flips,independent_learning_trajectories_for_this_comparison=1,
                improvement_instruction_changed=False,
                references=references)
    target=HOME/"evidence/research-synthesis-20261122"
    target.mkdir(exist_ok=True)
    store_new(target/"audit.json",result)
    exposure=dict(scope="evaluation_exposure_only",source_package="expanded_20261122",
                  source_count=20,task_families=["mass","flow"],waves=["expanded100-20261122","repeat100-20261122"],
                  public_tasks_sha256=sha(HOME/"evidence/expanded100-20261122/expanded-public/tasks.json"),
                  eligible_as_new_unseen_evaluation=False,used_for_policy_selection_in_these_waves=False,
                  observed_purpose="frozen evaluation and retrospective diagnostics")
    store_new(target/"evaluation-exposure.json",exposure)
    print(json.dumps(result))


if __name__=="__main__":
    main()
