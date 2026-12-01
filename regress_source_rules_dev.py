"""Offline entry-point regression with original responses and public miniature fixtures."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from audit_water import decode
from source_view import expr,review,validate

HOME=Path(__file__).resolve().parent
FROZEN=HOME/"evidence/source-interface-20261122"
OUT=HOME/"evidence/source-rules-dev-20261122"


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def snapshot(folder):
    return {str(p.relative_to(folder)):digest(p) for p in sorted(folder.rglob("*")) if p.is_file()}


def ledger():
    folders=["engineering-20261121","pack-dev-stage2","qual-round-20261121","source-interface-20261122"]
    return {n:{p.name:digest(p) for p in sorted((HOME/"evidence"/n/"calls").glob("*.request.json"))} for n in folders}


def cli(*args):
    run=subprocess.run([sys.executable,"-B",str(HOME/"source_rules_dev.py"),*map(str,args)],
                       capture_output=True,text=True,encoding="utf8",cwd=HOME)
    return run.returncode,json.loads(run.stdout)


def main():
    before,accounts=snapshot(FROZEN),ledger()
    plan=json.loads((FROZEN/"plan.json").read_bytes())
    for name,h in plan["hashes"].items():
        assert digest(FROZEN/"source"/name)==h==digest(HOME/name)
    preserved=[]
    checks=[]
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        def file(name,value):
            p=work/name
            p.write_text(json.dumps(value),encoding="utf8")
            return p
        def test(name,p,case,rc,passed=None,path=None):
            args=["check",file("proposal.json",p)]
            if case is not None:
                args+=["--case",file("case.json",case)]
            code,result=cli(*args)
            assert code==rc,(name,result)
            if passed is not None:
                assert result["verdict"]["passed"] is passed,name
            if path is not None:
                assert result["issues"][0]["path"]==path,(name,result)
            checks.append(dict(name=name,exit=code,result=result))
            return result
        for i in (1,2):
            response=FROZEN/"calls"/f"{i}.response.json"
            raw=json.loads(response.read_bytes())
            p=decode(raw["output"])
            validate(p)
            observed=review(plan["dev"][0][0],dict(**plan["old_parent"],**p))
            assert observed=={"passed":False,"applicable":1,"error":"ValueError"}
            binding=p["source_rules"][0]["let"]["bal"]
            try:
                expr(binding,{"files":{}})
            except ValueError as exc:
                error=str(exc)
            else:
                raise AssertionError(i)
            assert error=="unsupported expression"
            new=test(f"archived attempt {i}",p,plan["dev"][0][0],1,path="source_rules[0].let.bal")
            assert new["verdict"] is None and ".get()" in new["issues"][0]["message"]
            preserved.append(dict(attempt=i,session=raw["session"],response_sha256=digest(response),
                                  proposal=p,old_verdict=observed,first_binding=binding,error=error))
        assert preserved[0]["proposal"]==preserved[1]["proposal"] and preserved[0]["session"]!=preserved[1]["session"]
        code,p=cli("example","proposal")
        code2,c=cli("example","case")
        assert code==code2==0
        guide_code,guide=cli("guide")
        assert guide_code==0 and guide["example"]==p and "trapz" in guide["functions"] and "range" not in guide["functions"]
        test("published example, preflight",p,None,0)
        test("published example, correct",p,c,0,True)
        bad=copy.deepcopy(c)
        bad["raw"]["artifact"]["amount"]=3
        test("valid rule rejects wrong amount",p,bad,0,False)
        skip=copy.deepcopy(c)
        skip["files"]={}
        assert test("inapplicable schema",p,skip,0,True)["verdict"]["applicable"]==0
        def policy(s):
            return {"source_rules":[{"when":"False","let":{},"accept":s}]}
        for name,s in [("unreachable method","files.get('x', [])"),("unknown function","len(range(3)) > 0"),
                       ("invalid arity","len() == 0"),("unknown name","future > 0"),
                       ("generator","sum(x for x in [1]) > 0"),("invalid syntax","1 <")]:
            assert test(name,policy(s),c,1,path="source_rules[0].accept")["verdict"] is None
        runtime=copy.deepcopy(c)
        runtime["files"]["sample.csv"]="run,volume\nA,2\n"
        test("runtime missing column",p,runtime,1,False,path="source_rules[0].let.selected")
        r={"source_rules":[{"when":"'sample.csv' in files","let":{"rs":"sortnum(files['sample.csv'],'litres')"},
                            "accept":"trapz([float(r['litres']) for r in rs],[0,1]) == 2.5"}]}
        test("additional numerical functions",r,c,0,True)
    assert snapshot(FROZEN)==before and ledger()==accounts
    assert sum(map(len,accounts.values()))==120
    OUT.mkdir(parents=True,exist_ok=True)
    artifact=dict(version="source-rules-dev-1",frozen_files_checked=len(before),original_attempts=preserved,
                  ledger_counts={n:len(v) for n,v in accounts.items()},model_requests_added=0,
                  source_sha256=digest(HOME/"source_rules_dev.py"),checks=checks)
    (OUT/"regression.json").write_text(json.dumps(artifact,ensure_ascii=False,indent=2),encoding="utf8")
    print(f"{len(checks)} CLI regressions passed; both archived failures reproduced; 120 prior requests, 0 new.")


if __name__=="__main__":
    main()
