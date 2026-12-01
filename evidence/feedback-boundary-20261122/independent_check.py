"""Independent post-hoc check using Decimal references; no vault or model access."""
import ast,csv,hashlib,io,json,math,sys
from decimal import Decimal
from collections import Counter
from pathlib import Path
OUT=Path(__file__).resolve().parent
HOME=OUT.parents[1]
sys.path.insert(0,str(HOME))
from execution_feedback_v3 import execution_feedback
from audit_water import decode
RUN=HOME/"evidence/improver100-20261122"
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def expected(c):
    if "balance.csv" in c["files"]:
        rows={r["item"]:Decimal(r["grams"]) for r in csv.DictReader(io.StringIO(c["files"]["balance.csv"]))}
        amount=(rows["loaded"]-rows["tare"])/(Decimal(1000)*Decimal(str(c["settings"]["density_kg_L"])))
    else:
        rows=[r for r in csv.DictReader(io.StringIO(c["files"]["meter.csv"])) if r["run"]==c["settings"]["run"]]
        pts=sorted((Decimal(r["time_s"]),Decimal(r["flow"])/(Decimal(60) if r["unit"]=="L/min" else Decimal(1))) for r in rows)
        amount=sum((b-a)*(x+y)/2 for (a,x),(b,y) in zip(pts,pts[1:]))
    return amount,"release" if amount<=Decimal(str(c["settings"]["capacity_L"])) else "hold"
def assess(c,a):
    amount,decision=expected(c);a=a if isinstance(a,dict) else {};v=a.get("amount")
    return dict(amount=type(v) in (int,float) and math.isfinite(v) and abs(Decimal(str(v))-amount)<=Decimal("1e-8"),decision=a.get("decision")==decision,evidence=a.get("evidence")==list(c["files"]))
def main():
    audit=read(OUT/"audit.json");grades=read(RUN/"independent-grades.json");tasks=read(RUN/"improver-public/tasks.json")
    before=sha(RUN/"independent-grades.json")
    for name,h in audit["input_hashes"].items():assert sha(HOME/name)==h,name
    with (OUT/"stage-transitions.csv").open(encoding="utf-8-sig",newline="") as f:table=list(csv.DictReader(f))
    assert len(table)==len(audit["rows"])==40
    for row,tab in zip(audit["rows"],table):
        for k,v in row.items():
            assert (ast.literal_eval(tab[k]) if isinstance(v,(bool,list,dict)) else tab[k])==v,(k,row["arm"],row["source"])
        arm,key=row["arm"],row["source"];case=tasks[key];trace=read(RUN/arm/(key+"-trace.json"))
        for stage in ("draft","final"):
            stem=RUN/arm/"calls"/f"{key}-{arm}-{stage}"
            req=read(Path(str(stem)+".request.json"));res=read(Path(str(stem)+".response.json"))
            assert res["httpStatus"]==200 and res["stop"]!="error"
            assert res["sent"]["messages"]==[{"role":"system","content":req["system"]},{"role":"user","content":req["user"]}]
            feedback=execution_feedback(case,decode(res["output"]));assert feedback==trace[stage]
            fields=assess(case,feedback["resolved_artifact"])
            assert row[stage+"_pass"]==all(fields.values())
            assert row[stage+"_wrong_fields"]==[k for k,v in fields.items() if not v]
            assert row[stage+"_warned"]==bool(feedback["internal_consistency_issues"] or feedback["calculator_errors"])
            assert row[stage+"_issues"]==feedback["internal_consistency_issues"]
            assert row[stage+"_calculator_errors"]==feedback["calculator_errors"]
            if stage=="final":
                sent=json.loads(req["user"].split("\n")[-1]);assert sent["execution"]==trace["draft"] and sent["files"]==case["files"]
                assert fields==grades["groups"][arm]["task_fields"][key]
                assert feedback["resolved_artifact"]==read(RUN/"improver-results"/f"{key}-{arm}.json")
                if "projected_artifact" in row:
                    artifact=feedback["resolved_artifact"]
                    projected=dict(artifact) if isinstance(artifact,dict) else artifact
                    if isinstance(projected,dict) and type(projected.get("amount")) in (int,float) and math.isfinite(projected["amount"]):
                        projected["decision"]="release" if projected["amount"]<=case["settings"]["capacity_L"] else "hold"
                    assert row["projected_artifact"]==projected
                    assert row["projection_changed"]==(projected!=artifact)
                    assert row["projected_pass"]==all(assess(case,projected).values())
    rows=audit["rows"]
    stats=dict(draft_pass=sum(r["draft_pass"] for r in rows),final_pass=sum(r["final_pass"] for r in rows),transitions=dict(Counter(r["transition"] for r in rows)))
    stats["warning_correctness_table"]={stage:dict(Counter(f"warned={r[stage+'_warned']},correct={r[stage+'_pass']}" for r in rows)) for stage in ("draft","final")}
    stats["warning_cleared"]=sum(r["draft_warned"] and not r["final_warned"] for r in rows)
    stats["correct_warned_drafts"]=[dict(arm=r["arm"],source=r["source"],issues=r["draft_issues"],calculator_errors=r["draft_calculator_errors"],final_pass=r["final_pass"]) for r in rows if r["draft_warned"] and r["draft_pass"]]
    stats["warning_cleared_and_task_repaired"]=sum(r["draft_warned"] and not r["final_warned"] and not r["draft_pass"] and r["final_pass"] for r in rows)
    stats["projection"]=dict(passed=sum(r["projected_pass"] for r in rows),gains=sum(r["projected_pass"] and not r["final_pass"] for r in rows),losses=sum(r["final_pass"] and not r["projected_pass"] for r in rows))
    stats["final_failure_signals"]=dict(decision_conflict=sum("decision contradicts the reported amount and capacity_L" in r["final_issues"] for r in rows if not r["final_pass"]),witness_conflict=sum("reported amount disagrees with evaluated witness" in r["final_issues"] for r in rows if not r["final_pass"]),calculator_error=sum(bool(r["final_calculator_errors"]) for r in rows if not r["final_pass"]),silent=sum(not r["final_warned"] for r in rows if not r["final_pass"]))
    assert before==sha(RUN/"independent-grades.json")
    result=dict(audit_sha256=sha(OUT/"audit.json"),csv_sha256=sha(OUT/"stage-transitions.csv"),independent_check_sha256=sha(Path(__file__)),input_hashes_verified=len(audit["input_hashes"]),stage_feedback_replayed=80,final_feedback_transport_verified=40,independent_decimal_arithmetic_verified=True,final_fields_match_frozen_grades=True,physical_sources=8,paired_executions=40,stats=stats,maintenance_model_calls=0,vault_opened=False,frozen_grades_unchanged=True)
    result["reviewed_report_sha256"]=sha(HOME/"FEEDBACK_BOUNDARY.md")
    if "tolerance_counterexample" in audit:
        counter=audit["tolerance_counterexample"];case=tasks[counter["source"]]
        original=counter["original_artifact"];projected=counter["projected_artifact"]
        reference,decision=expected(case)
        assert reference==Decimal("2.17") and Decimal(str(case["settings"]["capacity_L"]))==reference
        assert Decimal(str(original["amount"]))-reference==Decimal("0.000000005")
        assert assess(case,original)==counter["original_fields"] and all(counter["original_fields"].values())
        assert projected==dict(original,decision="hold")
        assert assess(case,projected)==counter["projected_fields"] and not all(counter["projected_fields"].values())
        assert execution_feedback(case,{"artifact":original})==counter["feedback"]
        assert counter["feedback"]["internal_consistency_issues"]==["decision contradicts the reported amount and capacity_L"]
        result["tolerance_counterexample_verified"]=True
        result["counterexample_is_separate_from_40_model_pairs"]=True
    (OUT/"independent-review.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    print(json.dumps(stats,indent=2))
if __name__=="__main__":main()
