"""Check the actual dispatch, source-only flips and frozen grade with opposite predictions."""
import hashlib,json,subprocess,sys,tempfile
from pathlib import Path
from reference import assess

ROOT=Path(__file__).resolve().parents[1]
PI=ROOT.parents[1]
def call(*args):
    return subprocess.check_output([sys.executable,"-B",*map(str,args)])
def main():
    freeze=json.loads((ROOT/"READY.json").read_bytes())
    assert hashlib.sha256((PI/"engineering_calc.py").read_bytes()).hexdigest()==freeze["pi_adapter_target_sha256"]
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)
        call(ROOT/"qualify.py","dispatch",p/"public")
        assert {f.name for f in (p/"public").iterdir()}=={"cases.json","pi_entry.py"}
        cases=json.loads((p/"public/cases.json").read_bytes())
        ref={k:assess(v)["correct"] for k,v in cases.items()}
        pairs=freeze["pairs"]
        for a,b in pairs:
            assert {k:v for k,v in cases[a].items() if k!="files"}=={k:v for k,v in cases[b].items() if k!="files"}
            assert cases[a]["files"]!=cases[b]["files"] and ref[a]!=ref[b]
        policy=PI/"evidence/pack-dev-stage2/deployment.json"
        checks=json.loads(call(p/"public/pi_entry.py",p/"public/cases.json",policy,PI))
        tests={"reference":ref,"inverted":{k:not v for k,v in ref.items()},"deployed":checks}
        results={}
        for label,v in tests.items():
            path=p/(label+".json")
            path.write_text(json.dumps(v))
            results[label]=json.loads(call(ROOT/"qualify.py","score",path))
            results[label]["both_sides_correct"]=sum(v[a]==ref[a] and v[b]==ref[b] for a,b in pairs)
        assert results["reference"]["both_sides_correct"]==3 and results["reference"]["false_accept"]==results["reference"]["false_reject"]==0
        assert results["inverted"]["false_accept"]==4 and results["inverted"]["false_reject"]==3
        print(json.dumps(results,indent=2))
if __name__=="__main__":
    main()

