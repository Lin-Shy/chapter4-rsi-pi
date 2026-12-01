"""Offline audit of observed gate ceilings, tradeoffs, and missing artifacts."""
import itertools
import json
from pathlib import Path
from engineering_study import read,sha
from paired_slot_host import store_new

HOME=Path(__file__).resolve().parent


def accepts(parent,candidate):
    retained=all(not old or new for old_row,new_row in zip(parent,candidate)
                 for old,new in zip(old_row,new_row))
    gained=any(all(new) and not all(old) for old,new in zip(parent,candidate))
    return retained and gained


def main():
    perfect=[[True]*3 for _ in range(2)]
    # All possible truth values of the six candidate fields under the implemented gate.
    assert not any(accepts(perfect,[list(bits[:3]),list(bits[3:])])
                   for bits in itertools.product((False,True),repeat=6))
    batches={
        "consistent50-20261122":["round1","round2"],
        "loopfix50-20261122":["round1","round2"],
        "trajectories100-20261122":[f"{track}-round{n}" for track in ("A","B") for n in (1,2)],
    }
    rows=[]
    for batch,labels in batches.items():
        events=HOME/"evidence"/batch/"events"
        for label in labels:
            pair={arm:[read(events/f"{label}-gate{j}-{arm}.json") for j in (0,1)]
                  for arm in ("parent","candidate")}
            fields={arm:[[r["fields"][key] for key in ("amount","decision","evidence")] for r in records]
                    for arm,records in pair.items()}
            decision=read(events/f"{label}-decision.json")
            valid_changed=not decision["issues"] and decision["candidate"]!=decision["parent"]
            reconstructed=bool(valid_changed and accepts(fields["parent"],fields["candidate"]))
            assert reconstructed==decision["accepted"]
            before=sum(all(r) for r in fields["parent"])
            after=sum(all(r) for r in fields["candidate"])
            missing=any(not isinstance(r["artifact"],dict) for records in pair.values() for r in records)
            if missing:
                reason="missing_artifact"
            elif before==2:
                reason="observed_parent_ceiling"
            elif decision["accepted"]:
                reason="accepted"
            elif not decision["retained"]:
                reason="field_tradeoff"
            else:
                reason="no_complete_gain"
            rows.append(dict(batch=batch,round=label,parent_complete=before,candidate_complete=after,
                             accepted=decision["accepted"],reason=reason,
                             decision_sha256=sha(events/f"{label}-decision.json")))
    counts={reason:sum(r["reason"]==reason for r in rows) for reason in sorted({r["reason"] for r in rows})}
    assert counts==dict(accepted=2,field_tradeoff=1,missing_artifact=1,no_complete_gain=1,observed_parent_ceiling=3)
    result=dict(model_calls=0,scope="eight observed decisions in four histories, not independent error-rate trials",
                candidate_boolean_patterns_at_perfect_parent=64,accepted_patterns_at_perfect_parent=0,
                counts=counts,rows=rows)
    target=HOME/"evidence/gate-capacity-20261122"
    target.mkdir(exist_ok=True)
    store_new(target/"audit.json",result)
    print(json.dumps(counts))


if __name__=="__main__":
    main()
