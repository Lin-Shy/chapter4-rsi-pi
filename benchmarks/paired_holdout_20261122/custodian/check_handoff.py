"""Exercise both production CLIs against a separate development-only release."""
import hashlib,json,shutil,subprocess,sys,tempfile
from pathlib import Path
import win32crypt

ROOT=Path(__file__).resolve().parents[1]
PI=ROOT.parents[1]
sys.path.insert(0,str(PI))
from paired_slot_host import ARMS,lock_versions

def write(path,obj):
    path.write_text(json.dumps(obj),encoding="utf8")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def call(args,ok=True):
    p=subprocess.run([sys.executable,"-B",*map(str,args)],capture_output=True)
    if (p.returncode==0)!=ok:
        raise RuntimeError(p.stderr.decode(errors="replace"))
    return p.stdout.strip().decode()

def main():
    fixture=PI/"evidence/pack-dev-stage2/inputs/C4X01"
    truth=json.loads((PI/"evidence/pack-dev-stage2/submissions/missing-C4X01.json").read_bytes())
    fp={p.name:json.loads(p.read_bytes()) for p in fixture.iterdir()}
    input_hash=sha(json.dumps(fp,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode())
    with tempfile.TemporaryDirectory() as tmp:
        stage=Path(tmp)/"fixture"
        (stage/"custodian").mkdir(parents=True)
        shutil.copyfile(ROOT/"seal_results.py",stage/"seal_results.py")
        shutil.copyfile(ROOT/"custodian/score_results.py",stage/"custodian/score_results.py")
        ready=dict(release="development-only",version="test",instances=12,commitment_sha256="development",dispatch_sha256="fixture")
        write(stage/"READY.json",ready)
        vault=dict(release=ready["release"],slots={str(i):dict(input_sha256=input_hash,expected=truth) for i in range(1,13)})
        (stage/"custodian/bundle.dpapi").write_bytes(win32crypt.CryptProtectData(json.dumps(vault).encode(),"fixture",None,None,None,1))
        run=stage/"run"
        lock_versions(run,ready,{arm:{"fixture":arm} for arm in ARMS})
        pin=sha((run/"versions.json").read_bytes())
        results=run/"results"
        results.mkdir()
        for i in range(1,13):
            slot=run/f"slot-{i:02}"
            for arm in ARMS:
                shutil.copytree(fixture,slot/arm)
                name=f"{i:02}-{arm}"
                if i==1 and arm=="A":
                    write(results/(name+".missing.json"),{"reason":"fixture transport failure"})
                elif i==1 and arm=="B":
                    (results/(name+".json")).write_bytes(b"not JSON")
                else:
                    write(results/(name+".json"),truth if i!=2 or arm!="base" else dict(truth,amount=truth["amount"]+1))
            write(slot/"receipt.json",dict(slot=i,versions=pin,files={p.name:sha(p.read_bytes()) for p in fixture.iterdir()}))
        seal=[stage/"seal_results.py",run,"--versions-sha256",pin]
        mark=results/"01-A.missing.json"
        saved=mark.read_bytes()
        mark.unlink()
        call(seal,False)
        mark.write_bytes(saved)
        seal_pin=call(seal)
        grade=[stage/"custodian/score_results.py",run,"--versions-sha256",pin,"--seal-sha256",seal_pin,"--output",stage/"score.json"]
        call(grade)
        result=json.loads((stage/"score.json").read_bytes())
        assert result["overall"]==dict(denominator=36,passed=33)
        assert result["arms"]["A"]["missing"]==1 and result["arms"]["B"]["invalid"]==1
        wrong=next(r for r in result["rows"] if r["slot"]==2 and r["arm"]=="base")
        assert wrong["fields"]==dict(decision=True,evidence=True,amount=False)
        (stage/"score.json").unlink()
        args=grade.copy()
        args[args.index(seal_pin)]="0"*64
        call(args,False)
        versions=run/"versions.json"
        original=versions.read_bytes()
        versions.write_bytes(original+b" ")
        call(grade,False)
        versions.write_bytes(original)
        output=results/"12-A.json"
        original=output.read_bytes()
        output.write_bytes(original+b" ")
        call(grade,False)
        output.write_bytes(original)
        source=run/"slot-01/B/records.json"
        source.write_bytes(source.read_bytes()+b" ")
        call(grade,False)
        assert not (stage/"score.json").exists()
    print("PASS: development only; 33/36, explicit missing, malformed, wrong numeric, incomplete grid, seal/version/output/input tamper; no real dispatch or model calls.")

if __name__=="__main__":
    main()

