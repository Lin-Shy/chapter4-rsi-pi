"""Read public inputs only and check per-instance data identity across releases."""
import hashlib
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[3]
C3=ROOT/"graduation-datasets/chapter03_simulation_tasks"
C4=ROOT/"chapter4-rsi-pi"
NEW=[C3/"expansion_20261121",C4/"benchmarks/expansion_20261121"]

def normalized(raw):
    try:
        obj=json.loads(raw)
    except (ValueError,UnicodeError):
        return raw.replace(b"\r\n",b"\n")
    return json.dumps(obj,sort_keys=True,separators=(",",":")).encode()

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def main():
    history=set()
    archive_ids=[]
    source_counts={}
    for group in ["development_20261118","development_batch_20261118"]:
        archives=sorted((C3/group/"dispatch").glob("*.zip"))
        source_counts[group]=len(archives)
        for path in archives:
            archive_ids.append(sha(path.read_bytes()))
            with ZipFile(path) as z:
                for member in z.namelist():
                    if not member.endswith("/"):
                        history.add(sha(normalized(z.read(member))))
    for base in [C4/"tasks/development",C4/"evidence/flow-20261121/samples",C4/"evidence/engineering-20261121/samples"]:
        paths=[p for p in base.rglob("*") if p.is_file() and (base.name=="samples" or "agent" in p.relative_to(base).parts)]
        source_counts[str(base.relative_to(C4)).replace("\\","/")]=len(paths)
        history.update(sha(normalized(p.read_bytes())) for p in paths)
    all_inputs=[]
    rowsets=[]
    empty_rows=0
    chapter_families=[]
    for folder in NEW:
        info=json.loads((folder/"READY.json").read_bytes())
        chapter_families.append({t["family"] for t in info["tasks"]})
        for t in info["tasks"]:
            with ZipFile(folder/t["archive"]) as z:
                s=normalized(z.read("settings.json"))
                rows=normalized(z.read("records.json"))
            all_inputs.append(sha(s+b"\x00"+rows))
            if rows!=b"[]":
                rowsets.append((folder,t["id"],sha(rows)))
            else:
                empty_rows+=1
    pair_collisions=len(all_inputs)-len(set(all_inputs))
    cross_rows={h for folder,_,h in rowsets if folder==NEW[0]} & {h for folder,_,h in rowsets if folder==NEW[1]}
    old_rows={h for _,_,h in rowsets}&history
    assert not pair_collisions and not cross_rows and not old_rows
    assert chapter_families[0].isdisjoint(chapter_families[1])
    by_chapter={str(i+3):len({h for f,_,h in rowsets if f==folder}) for i,folder in enumerate(NEW)}
    result=dict(previous_public_inputs=source_counts,prior_reused_archive_copies=sum(n-1 for n in Counter(archive_ids).values()),
                total_instances=len(all_inputs),duplicate_settings_and_records=pair_collisions,
                distinct_nonempty_record_tables=by_chapter,empty_tables_for_node_equations=empty_rows,
                cross_chapter_equal_nonempty_record_tables=len(cross_rows),historical_equal_nonempty_record_tables=len(old_rows),
                historical_unique_member_digests=len(history))
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    main()

