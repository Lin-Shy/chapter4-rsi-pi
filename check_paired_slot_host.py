"""Zero-call contract test using one previously exposed development package."""
import json
from pathlib import Path
import tempfile

from paired_slot_host import ARMS,digest,lock_versions,stage_slot

HOME=Path(__file__).resolve().parent
FIXTURE=HOME/"evidence/pack-dev-stage2/inputs/C4X01"
READY=HOME/"benchmarks/paired_holdout_20261122/READY.json"


def check():
    before=READY.read_bytes()
    with tempfile.TemporaryDirectory() as directory:
        tmp=Path(directory)
        stub=tmp/"dispatch.py"
        stub.write_text(
            "import pathlib,shutil,sys\n"
            "slot,dest,flag,permit=sys.argv[1:]\n"
            "assert slot in ('1','2') and flag=='--permit' and permit=='DEVELOPMENT-ONLY'\n"
            f"shutil.copytree({str(FIXTURE)!r},dest)\n"
            "if slot=='2' and pathlib.Path(dest).name=='B':\n"
            "    (pathlib.Path(dest)/'settings.json').write_bytes(b'{}')\n",
            encoding="utf8")
        run=tmp/"development-run"
        fake=dict(instances=12,release="fixture",commitment_sha256="fixture",dispatch_sha256=digest(stub.read_bytes()))
        policies={a:{"task":"fixture-"+a} for a in ARMS}
        try:
            stage_slot(run,stub,1,"DEVELOPMENT-ONLY")
        except FileNotFoundError:
            pass
        else:
            raise AssertionError("Dispatch before lock")
        lock_versions(run,fake,policies)
        payloads=stage_slot(run,stub,1,"DEVELOPMENT-ONLY")
        expected={p.name:p.read_bytes().decode("utf-8-sig") for p in FIXTURE.iterdir()}
        assert all(files==expected for files in payloads.values())
        assert "DEVELOPMENT-ONLY" not in json.dumps(payloads)
        assert stage_slot(run,stub,1,"DEVELOPMENT-ONLY")==payloads
        try:
            lock_versions(run,fake,{**policies,"A":{"task":"different"}})
        except ValueError:
            pass
        else:
            raise AssertionError("Modified checkpoint accepted")
        try:
            stage_slot(run,stub,2,"DEVELOPMENT-ONLY")
        except ValueError as exc:
            assert "differ across arms" in str(exc)
        else:
            raise AssertionError("Input mismatch accepted")
        assert not (run/"slot-02").exists()
        (run/"slot-01/A/settings.json").write_bytes(b'{}')
        try:
            stage_slot(run,stub,1,"DEVELOPMENT-ONLY")
        except ValueError as exc:
            assert "receipt" in str(exc)
        else:
            raise AssertionError("Modified input accepted")
    assert READY.read_bytes()==before
    print("PASS: development C4X01 only; locked versions, three matching payloads, resume, mismatch and tamper checks. No real dispatch or model calls.")


if __name__=="__main__":
    check()
