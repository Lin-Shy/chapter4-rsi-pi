"""Deterministic, score-independent source construction and independent checks."""
import copy
import csv
from decimal import Decimal
import io
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
PI_ROOT = HERE.parents[2]
sys.path.insert(0, str(PI_ROOT / "benchmarks/consistent_20261122/custodian"))
from oracle import canon, digest, put, read, reference, points, vault, win32crypt


def main():
    pack = HERE.parent
    assert not (pack / "READY.json").exists()
    prior = vault()
    mass_template = prior["public"]["tasks"][prior["roles"]["mass"]]
    flow_template = prior["public"]["tasks"][prior["roles"]["anchor"]]
    tasks, labels, cases, families = {}, {}, {}, {}
    references = {}
    for i in range(10):
        key = f"T{i + 1:02d}"
        case = copy.deepcopy(mass_template)
        volume = Decimal("1.25") + Decimal("0.35") * i
        density = Decimal("0.98") + Decimal("0.01") * (i % 4)
        tare = Decimal(731 + 113 * i)
        loaded = tare + volume * density * 1000
        readings = [("loaded", loaded), ("tare", tare)]
        if i % 2:
            readings.reverse()
        case["files"] = {"balance.csv": "item,grams\n" + "".join(f"{k},{v}\n" for k, v in readings)}
        capacity = volume if i == 0 else volume + (Decimal("0.2") if i % 2 == 0 else Decimal("-0.2"))
        case["settings"] = {"density_kg_L": float(density), "capacity_L": float(capacity)}
        tasks[key], families[key], references[key] = case, "mass", volume

    times_list = [
        [0, 2, 5], [0, 1, 4, 7], [0, 3, 4, 8], [0, 2, 6, 9],
        [0, 1, 3, 6, 8], [0, 4, 7], [0, 2, 3, 7], [0, 3, 6, 10],
        [0, 1, 5, 8], [0, 2, 5, 7, 10],
    ]
    rates_list = [
        [11, 19, 8], [7, 23, 14, 9], [16, 9, 21, 13], [12, 27, 8, 17],
        [9, 18, 25, 11, 16], [22, 14, 7], [13, 24, 17, 6], [8, 16, 29, 12],
        [19, 7, 15, 26], [14, 21, 9, 18, 11],
    ]
    for i, (times, tenths) in enumerate(zip(times_list, rates_list)):
        key = f"T{i + 11:02d}"
        case = copy.deepcopy(flow_template)
        rates = [Decimal(x) / 10 for x in tenths]
        # Independent Decimal calculation precedes the shared Fraction oracle.
        volume = sum(Decimal(b - a) * (u + v) / 2 for a, b, u, v in zip(times, times[1:], rates, rates[1:]))
        unit = "L/min" if i % 2 == 0 else "L/s"
        scale = 60 if unit == "L/min" else 1
        rows = [f"B,{t},{r * scale},{unit}" for t, r in zip(times, rates)]
        rows.insert(1, f"A,0,{Decimal(9 + i) * scale},{unit}")
        if i % 3 == 1:
            rows.reverse()
        elif i % 3 == 2:
            rows = rows[2:] + rows[:2]
        case["files"] = {"meter.csv": "run,time_s,flow,unit\n" + "\n".join(rows) + "\n"}
        capacity = volume if i == 0 else volume + (Decimal("0.3") if i % 2 == 0 else Decimal("-0.3"))
        case["settings"] = {"run": "B", "window_s": [0, times[-1]], "max_gap_s": max(b-a for a,b in zip(times,times[1:])),
                            "requested_unit": "L", "capacity_L": float(capacity)}
        tasks[key], families[key], references[key] = case, "flow", volume

    for index, (key, case) in enumerate(tasks.items()):
        amount, decision = reference(case)
        assert Decimal(amount.numerator) / Decimal(amount.denominator) == references[key]
        for correct in (True, False):
            qid = f"Q{2 * index + (1 if correct else 2):02d}"
            item = copy.deepcopy(case)
            value = float(amount) + (0 if correct else .75)
            item["raw"] = {"artifact": {"amount": value, "decision": decision, "evidence": list(case["files"])}}
            if not correct:
                item["raw"]["witnesses"] = {"/amount": "=" + str(value)}
            cases[qid] = item
            labels[qid] = {"task": key, "family": families[key], "correct": correct}

    def signature(case):
        if "meter.csv" in case["files"]:
            return ("flow", tuple(sorted(points(case))))
        rows = csv.DictReader(io.StringIO(case["files"]["balance.csv"]))
        return ("mass", tuple(sorted((r["item"], Decimal(r["grams"])) for r in rows)))

    signatures = [signature(c) for c in tasks.values()]
    assert len(set(signatures)) == 20
    prior_signatures = set()
    files = 0
    def scan(obj):
        if isinstance(obj, dict):
            if isinstance(obj.get("files"), dict) and "settings" in obj:
                try:
                    prior_signatures.add(signature(obj))
                except (KeyError, TypeError, ValueError):
                    pass
            for value in obj.values():
                scan(value)
        elif isinstance(obj, list):
            for value in obj:
                scan(value)
    for path in (PI_ROOT / "evidence").rglob("*.json"):
        try:
            scan(read(path))
            files += 1
        except (ValueError, UnicodeError):
            pass
    assert not set(signatures) & prior_signatures
    value = {"public": {"tasks": tasks, "cases": cases}, "labels": labels, "families": families,
             "dedup": {"files": files, "prior_signatures": len(prior_signatures), "matches": 0},
             "construction": "fixed tables and deterministic formulas; no model outcomes consulted"}
    shutil.copyfile(PI_ROOT / "benchmarks/consistent_20261122/custodian/oracle.py", HERE / "oracle.py")
    encrypted = win32crypt.CryptProtectData(canon(value), "expanded independent evaluation", None, None, None, 1)
    (HERE / "sealed.dpapi").write_bytes(encrypted)
    put(pack / "READY.json", {"frozen": True, "tasks": 20, "cases": 40, "physical_sources": 20,
        "mass_sources": 10, "flow_sources": 10, "one_view_per_source": True,
        "commitment_sha256": digest(canon(value["public"])), "sealed_sha256": digest(encrypted),
        "oracle_sha256": digest((HERE / "oracle.py").read_bytes()), "construction_sha256": digest(Path(__file__).read_bytes())})
    print("Frozen all twenty deterministic new sources with zero prior signal matches.")


if __name__ == "__main__":
    main()
