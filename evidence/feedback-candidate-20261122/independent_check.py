"""Independent offline checks; no provider calls or mutation of frozen records."""
from pathlib import Path
import contextlib,io,json,hashlib,math,random,sys,tempfile
from fractions import Fraction
OUT=Path(__file__).resolve().parent
HOME=OUT.parents[1]
sys.path.insert(0,str(HOME))
import check_feedback_candidate as original
from execution_feedback_candidate import decision_analysis,AMOUNT_TOLERANCE

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def main():
    frozen=read(OUT/"checks.json")
    for n,h in frozen["input_hashes"].items():assert sha(HOME/n)==h,n
    original_hash=sha(OUT/"checks.json")
    grades=HOME/"evidence/improver100-20261122/independent-grades.json"
    oldgrades=sha(grades)
    with tempfile.TemporaryDirectory(prefix="feedback-candidate-review-") as d:
        original.OUT=Path(d)
        with contextlib.redirect_stdout(io.StringIO()):original.main()
        repeated=read(Path(d)/"checks.json")
        assert repeated==frozen
    # Independent seeded exact-source search including extreme exponents, signed
    # zero, subnormal values, threshold equality, and adjacent binary64 values.
    rng=random.Random(20261122)
    caps=[0.,-0.,2.17,-2.17,1e-320,-1e-320,1e-308,1e-8,-1e-8,1e15,1e100,1e300]
    caps += [math.ldexp(rng.uniform(-1,1),rng.randint(-1070,1010)) for _ in range(180)]
    accepted=0;unavailable=0
    eps=Fraction("0.00000001")
    for cap in caps:
        threshold=Fraction(str(cap))
        spacing=Fraction.from_float(math.ulp(cap))
        offsets=[Fraction(0),eps/2,-eps/2,eps,-eps,2*eps,-2*eps,spacing/4,-spacing/4,spacing,-spacing]
        for delta in offsets:
            truth=threshold+delta
            try:rounded=float(truth)
            except OverflowError:continue
            if not math.isfinite(rounded):continue
            decision="release" if truth<=threshold else "hold"
            reports=[rounded,math.nextafter(rounded,math.inf),math.nextafter(rounded,-math.inf)]
            for error in [-eps,eps,-eps/2,eps/2]:
                try:reports.append(float(truth+error))
                except OverflowError:pass
            for report in reports:
                if not math.isfinite(report) or not math.isclose(report,rounded,rel_tol=0,abs_tol=AMOUNT_TOLERANCE):continue
                result=decision_analysis(report,cap,decision)
                assert result["status"]!="contradiction",(truth,report,cap,decision,result)
                if result["status"]=="unavailable":unavailable+=1
                else:assert decision in result["compatible_decisions"]
                accepted+=1
    assert sha(OUT/"checks.json")==original_hash and sha(grades)==oldgrades
    production_refs=[]
    for p in HOME.glob("*.py"):
        if p.name in ("execution_feedback_candidate.py","check_feedback_candidate.py"):continue
        if "execution_feedback_candidate" in p.read_text(encoding="utf8"):production_refs.append(p.name)
    assert not production_refs,production_refs
    result=dict(checks_sha256=original_hash,candidate_sha256=sha(HOME/"execution_feedback_candidate.py"),report_sha256=sha(HOME/"FEEDBACK_CANDIDATE.md"),independent_check_sha256=sha(Path(__file__)),researcher_checks_reproduced_exactly=True,original_accepted_boundary_checks=frozen["accepted_boundary_checks"],additional_accepted_exact_source_combinations=accepted,additional_unavailable=unavailable,additional_false_contradictions=0,historical_stages_replayed=80,stage_statistics=frozen["stats"],production_imports_observed=production_refs,frozen_grades_unchanged=True,maintenance_model_calls=0,scope="Finite deterministic tests, not a full-domain proof or model-behavior evaluation")
    (OUT/"independent-review.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    print(json.dumps({k:v for k,v in result.items() if k!="stage_statistics"},indent=2))
if __name__=="__main__":main()
