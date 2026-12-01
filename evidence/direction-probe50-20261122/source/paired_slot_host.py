"""Slot-based input staging for a budgeted run; no inference or grading in this module."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ARMS = ("base", "A", "B")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def store_new(path, obj):
    data=json.dumps(obj,ensure_ascii=False,indent=2).encode()
    if path.exists():
        if path.read_bytes()!=data:
            raise ValueError(f"Frozen content differs: {path.name}")
        return
    with path.open("xb") as f:
        f.write(data)


def lock_versions(run, ready, policies):
    if set(policies)!=set(ARMS) or ready["instances"]!=12:
        raise ValueError("Expected three arms and twelve slots")
    run.mkdir(parents=True,exist_ok=True)
    store_new(run/"versions.json",dict(release=ready["release"],commitment=ready["commitment_sha256"],
              dispatcher=ready["dispatch_sha256"],policies={a:policies[a] for a in ARMS}))


def inspect_payload(folder):
    entries=sorted(folder.iterdir())
    if len(entries)!=3 or any(p.is_symlink() or not p.is_file() for p in entries):
        raise ValueError("Expected exactly three dispatched regular files")
    return {p.name:digest(p.read_bytes()) for p in entries}


def stage_slot(run, dispatcher, slot, permit):
    if type(slot) is not int or not 1<=slot<=12 or not permit:
        raise ValueError("Expected slot 1–12 and its permit")
    versions=run/"versions.json"
    lock=json.loads(versions.read_bytes())
    if digest(dispatcher.read_bytes())!=lock["dispatcher"]:
        raise ValueError("Dispatcher differs from frozen public release")
    destination=run/f"slot-{slot:02}"
    if destination.exists():
        return load_slot(run,slot)
    with tempfile.TemporaryDirectory(dir=run) as temp:
        batch=Path(temp)/"batch"
        batch.mkdir()
        hashes=None
        for arm in ARMS:
            target=batch/arm
            result=subprocess.run([sys.executable,"-B",str(dispatcher.resolve()),str(slot),str(target.resolve()),
                                   "--permit",permit],capture_output=True)
            if result.returncode:
                raise RuntimeError(f"Dispatch failed for slot {slot}, arm {arm}, exit {result.returncode}")
            files=inspect_payload(target)
            if hashes is not None and files!=hashes:
                raise ValueError("Paired inputs differ across arms")
            hashes=files
        store_new(batch/"receipt.json",dict(slot=slot,versions=digest(versions.read_bytes()),files=hashes))
        batch.rename(destination)
    return load_slot(run,slot)


def load_slot(run,slot):
    folder=run/f"slot-{slot:02}"
    receipt=json.loads((folder/"receipt.json").read_bytes())
    if receipt["slot"]!=slot or receipt["versions"]!=digest((run/"versions.json").read_bytes()):
        raise ValueError("Slot receipt does not match frozen versions")
    payloads={}
    for arm in ARMS:
        if inspect_payload(folder/arm)!=receipt["files"]:
            raise ValueError("Dispatched files differ from slot receipt")
        payloads[arm]={name:(folder/arm/name).read_bytes().decode("utf-8-sig") for name in receipt["files"]}
    return payloads
