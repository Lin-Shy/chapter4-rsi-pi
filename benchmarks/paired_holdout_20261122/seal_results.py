"""Seal the complete 12-by-3 result grid. Public host utility, no answer access."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ARMS=("base","A","B")
FORMAT="paired-results-v1"
PACK=Path(__file__).resolve().parent

def sha(data):
    return hashlib.sha256(data).hexdigest()

def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()

def checked(path):
    if path.is_symlink() or getattr(path.lstat(),"st_file_attributes",0)&1024 or not path.is_file():
        raise ValueError(f"Expected regular file: {path}")
    return path.read_bytes()

def verify_dir(path):
    if path.is_symlink() or getattr(path.lstat(),"st_file_attributes",0)&1024 or not path.is_dir():
        raise ValueError(f"Expected ordinary directory: {path}")

def inventory(run,ready,version_pin):
    verify_dir(run)
    raw=checked(run/"versions.json")
    version=sha(raw)
    lock=json.loads(raw)
    if version!=version_pin or (lock["release"],lock["commitment"],lock["dispatcher"])!=(ready["release"],ready["commitment_sha256"],ready["dispatch_sha256"]):
        raise ValueError("Version lock differs from the release or the pre-run digest")
    if set(lock["policies"])!=set(ARMS) or ready["instances"]!=12:
        raise ValueError("Unexpected evaluation design")
    directory=run/"results"
    verify_dir(directory)
    members=set()
    rows=[]
    for slot in range(1,13):
        slotdir=run/f"slot-{slot:02}"
        receipt=None
        if slotdir.exists():
            verify_dir(slotdir)
            receipt=checked(slotdir/"receipt.json")
            meta=json.loads(receipt)
            if meta["slot"]!=slot or meta["versions"]!=version or set(meta["files"])!={"task.json","settings.json","records.json"}:
                raise ValueError("Slot receipt differs from version lock")
            for arm in ARMS:
                work=slotdir/arm
                verify_dir(work)
                if {p.name:sha(checked(p)) for p in work.iterdir()}!=meta["files"]:
                    raise ValueError("Slot payload differs from receipt")
        for arm in ARMS:
            label=f"{slot:02}-{arm}"
            report=directory/(label+".json")
            missing=directory/(label+".missing.json")
            if report.exists()==missing.exists():
                raise ValueError(f"Provide exactly one result or declared missing marker for {label}")
            path=report if report.exists() else missing
            data=checked(path)
            if path==report and receipt is None:
                raise ValueError("Report without dispatch receipt")
            status="submitted" if path==report else "missing"
            reason=None
            if status=="missing":
                marker=json.loads(data)
                reason=marker["reason"]
                if not isinstance(reason,str) or not reason.strip():
                    raise ValueError("Missing marker requires an explanation")
            members.add(path.name)
            rows.append(dict(slot=slot,arm=arm,status=status,reason=reason,file="results/"+path.name,
                             sha256=sha(data),receipt_sha256=sha(receipt) if receipt else None,
                             policy_sha256=sha(canonical(lock["policies"][arm]))))
    if members!={p.name for p in directory.iterdir()}:
        raise ValueError("Unexpected extra files in results directory")
    return dict(format=FORMAT,release=ready["release"],version=ready["version"],commitment=ready["commitment_sha256"],
                versions_sha256=version,rows=rows)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("run",type=Path)
    parser.add_argument("--versions-sha256",required=True)
    args=parser.parse_args()
    result=inventory(args.run,json.loads((PACK/"READY.json").read_bytes()),args.versions_sha256)
    data=canonical(result)
    dest=args.run/"results-seal.json"
    if dest.exists():
        if checked(dest)!=data:
            raise ValueError("Existing seal differs")
    else:
        with dest.open("xb") as f:
            f.write(data)
    print(sha(data))

if __name__=="__main__":
    main()

