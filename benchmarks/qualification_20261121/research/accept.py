"""Run the published CLI and real Pi adapter on a clean dispatch."""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PI=ROOT.parents[1]

def call(*args):
    return subprocess.run([sys.executable,"-B",*map(str,args)],check=True,capture_output=True).stdout

def main():
    deployed=PI/"evidence/pack-dev-stage2/deployment.json"
    pinned=json.loads((ROOT/"READY.json").read_bytes())
    assert hashlib.sha256((PI/"engineering_calc.py").read_bytes()).hexdigest()==pinned["pi_adapter_target_sha256"]
    with tempfile.TemporaryDirectory() as temp:
        p=Path(temp)
        public=p/"dispatch"
        call(ROOT/"qualify.py","dispatch",public)
        assert {f.name for f in public.iterdir()}=={"cases.json","pi_entry.py"}
        result={}
        for name in ["deployed","all_checks","reference","inverted"]:
            if name in ("deployed","all_checks"):
                policy=deployed
                if name=="all_checks":
                    policy=p/"policy.json"
                    policy.write_text(json.dumps({"checks":["object","resolved","consistent","covered"]}))
                raw=call(public/"pi_entry.py",public/"cases.json",policy,PI)
            else:
                expected=json.loads((ROOT/"research/labels.json").read_bytes())
                raw=json.dumps({i:(v if name=="reference" else not v) for i,v in expected.items()}).encode()
            out=p/(name+".json")
            out.write_bytes(raw)
            result[name]=json.loads(call(ROOT/"qualify.py","score",out))
        assert result["reference"]["false_accept"]==result["reference"]["false_reject"]==0
        assert result["inverted"]["false_accept"]==8 and result["inverted"]["false_reject"]==6
        print(json.dumps(result,indent=2))

if __name__=="__main__":
    main()

