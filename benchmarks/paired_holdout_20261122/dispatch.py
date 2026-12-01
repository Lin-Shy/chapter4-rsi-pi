"""Blind delivery of one budget-released slot. No grading or custodian dependencies."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile

ROOT=Path(__file__).resolve().parent

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("slot",type=int,choices=range(1,13))
    parser.add_argument("destination",type=Path)
    parser.add_argument("--permit",type=Path)
    args=parser.parse_args()
    if not args.permit:
        parser.exit(3,"sealed: a custodian-issued permit for this slot is required\n")
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.exceptions import InvalidTag
    ready=json.loads((ROOT/"READY.json").read_bytes())
    token=json.loads(args.permit.read_bytes())
    if token["release"]!=ready["release"] or token["slot"]!=args.slot:
        parser.exit(3,"permit does not match release and slot\n")
    blob=(ROOT/"blobs"/f"{args.slot:02}.bin").read_bytes()
    if hashlib.sha256(blob).hexdigest()!=token["sha256"]:
        parser.exit(3,"sealed package digest mismatch\n")
    try:
        raw=AESGCM(base64.b64decode(token["key"],validate=True)).decrypt(
            blob[:12],blob[12:],f"{ready['release']}/{args.slot}".encode())
    except InvalidTag:
        parser.exit(3,"invalid permit\n")
    files=json.loads(raw)
    if set(files)!={"task.json","settings.json","records.json"}:
        raise ValueError("invalid dispatch members")
    dest=args.destination
    if dest.exists():
        raise FileExistsError(dest)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage=Path(tmp)/"inputs"
        stage.mkdir()
        for name,data in files.items():
            (stage/name).write_text(json.dumps(data,sort_keys=True,indent=2)+"\n",encoding="utf8")
        os.rename(stage,dest)

if __name__=="__main__":
    main()

