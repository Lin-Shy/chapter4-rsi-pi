"""Offline Audit, Statistical Summary & Complementary Pareto Branch DAG Merge for Chapter 4 v3."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cfd_rsi_v3.coevo_rsi_orchestrator import (
    MAIN_AND_ABLATION_CONFIGS,
    CachedSplitEvaluator,
    TransportIsolatedV3Bridge,
    compute_pass2_and_flip_metrics,
    run_hierarchical_task,
)
from cfd_rsi_v3.freeze_v3_protocol import PROBES_REF_PATH, sha256_file
from cfd_rsi_v3.hierarchical_benchmark import (
    FAMILIES_V3,
    build_hierarchical_benchmark_120,
    compute_v3_vaudit_sha256,
)
from cfd_rsi_v3.linux_real_transfer import (
    build_real_solver_transfer_16,
    evaluate_real_transfer_response,
)
from cfd_rsi_v3.pareto_tree import GenomeDAGStore, _merge_complementary_genomes
from cfd_rsi_v3.run_v3_study import summarize_layer_and_family

FORMAL_DIR = Path(__file__).resolve().parent / "runs" / "hierarchical_coevo_v3_formal"
DIAG_DIR = Path(__file__).resolve().parent / "runs" / "hierarchical_coevo_v3_diag_787"


def wilson_ci_95(k: int, n: int) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    z = 1.959964
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def summarize_ledger(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"rows": 0, "settled": 0, "input": 0, "output": 0, "cache": 0}
    rows = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    settled = [r for r in rows if r.get("status") == "settled"]
    dev_s = [r for r in settled if r.get("phase") == "dev"]
    eval_s = [r for r in settled if r.get("phase") == "eval"]
    return {
        "rows": len(rows),
        "settled": len(settled),
        "dev_settled": len(dev_s),
        "eval_settled": len(eval_s),
        "input": sum((r.get("usage") or {}).get("input", 0) for r in settled),
        "output": sum((r.get("usage") or {}).get("output", 0) for r in settled),
        "cache": sum((r.get("usage") or {}).get("cacheRead", 0) for r in settled),
    }


def print_summary() -> None:
    s = json.loads((FORMAL_DIR / "study_v3_summary.json").read_text(encoding="utf-8"))
    print(f"V_audit SHA-256 live={compute_v3_vaudit_sha256()[:16]}... sealed={s['vaudit_sha256'][:16]}...")
    print("Diag ledger:", summarize_ledger(DIAG_DIR / "ledger_v3.jsonl"))
    print("Formal ledger:", summarize_ledger(FORMAL_DIR / "ledger_v3.jsonl"))
    print()
    for k, v in s["arms"].items():
        te = v["test_evaluation"]
        m = te["metrics"]
        n_pass = int(m["passed_count"])
        lo, hi = wilson_ci_95(n_pass, 80)
        fams = " ".join(f"{fk[:2]}:{fv:.1f}" for fk, fv in te["family_scores"].items())
        print(
            f"{k:25s} | dev={v['dev_metrics'].get('dev_pass_rate', 0):.4f} | "
            f"test={m['test_pass_rate']:.4f} ({n_pass:2d}/80, 95%CI [{lo:.3f},{hi:.3f}]) | "
            f"fields={int(m['fields_correct']):3d}/570 ({m['test_field_accuracy']*100:5.1f}%) | "
            f"R_keep={m['field_retention']:.4f} | "
            f"L1={te['layer_pass_rates']['L1']:.3f} L2={te['layer_pass_rates']['L2']:.3f} L3={te['layer_pass_rates']['L3']:.3f} | {fams}"
        )
    print("\nPASS2:", json.dumps(s.get("pass2_repeat", {}), indent=2))
    print("\nREAL16:", json.dumps({k: {"pass": v["passed_count"], "rate": v["closed_loop_pass_rate"], "stages": v["stage_rates"]} for k, v in s.get("real_16_transfer", {}).items()}, indent=2))


def run_pareto_archive_merge_eval() -> None:
    """Merge complementary Pareto frontier branches (`Ours_seed1` + `Ours_seed3`) via Innovation 3 DAG merge
    and evaluate the merged genome on `80 test` (w1 + w2 pass^2) and `16 real blastFoam` cases."""
    s_path = FORMAL_DIR / "study_v3_summary.json"
    s = json.loads(s_path.read_text(encoding="utf-8"))
    if "Ours_pareto_merge" in s["arms"]:
        print("[Skip] Ours_pareto_merge already evaluated.")
        return

    vaudit_sha = s["vaudit_sha256"]
    store = GenomeDAGStore(FORMAL_DIR / "genomes", vaudit_sha)
    g1 = store.get(s["arms"]["Ours_seed1"]["deployed_version_id"])
    g3 = store.get(s["arms"]["Ours_seed3"]["deployed_version_id"])

    # Determine donor advantage families strictly from `24 dev` scores (NEVER from `test`!)
    dev1 = s["arms"]["Ours_seed1"]["dev_family_scores"]
    dev3 = s["arms"]["Ours_seed3"]["dev_family_scores"]
    donor_fams = {f for f in FAMILIES_V3 if dev3.get(f, 0.0) > dev1.get(f, 0.0) + 1e-6}
    print(f"[Pareto Archive Merge] Primary={g1.version_id} + Donor={g3.version_id} on dev-advantage families={sorted(donor_fams)}")

    merged = _merge_complementary_genomes(g1, g3, donor_fams)
    assert merged is not None, "Complementary DAG merge returned None!"
    print(f"[Merged Genome] {merged.version_id} skills={sorted(merged.skills['functions'].keys())} parents={merged.parent_ids}")

    all_tasks = build_hierarchical_benchmark_120()
    dev_tasks = [t for t in all_tasks if t.split == "dev"]
    test_tasks = [t for t in all_tasks if t.split == "test"]
    real_16 = build_real_solver_transfer_16()
    real_refs = json.loads(PROBES_REF_PATH.read_text(encoding="utf-8"))
    rc = json.loads((FORMAL_DIR / "root_baseline_cache.json").read_text(encoding="utf-8"))
    root_dev_eval = rc["root_dev_eval"]
    root_test_w1 = rc["root_test_w1"]

    cfg = MAIN_AND_ABLATION_CONFIGS["Ours_seed1"]
    bridge = TransportIsolatedV3Bridge(FORMAL_DIR, global_hard_cap=400)
    try:
        dev_eval = CachedSplitEvaluator(bridge, dev_tasks)
        test_eval = CachedSplitEvaluator(bridge, test_tasks)

        m_dev = dev_eval.evaluate_genome(
            merged, cfg, tag_prefix="merge-dev", phase="dev", use_cache=False, root_field_baseline=root_dev_eval["field_vectors"]
        )
        merged_scored = type(merged)(
            skills=merged.skills,
            verifiers=merged.verifiers,
            meta_config=merged.meta_config,
            audit_sha256=merged.audit_sha256,
            parent_ids=merged.parent_ids,
            metrics=m_dev["metrics"],
            family_scores=m_dev["family_scores"],
            rationale=merged.rationale,
            origin_op="merge",
            version_id=merged.version_id,
        )
        store.register(merged_scored)
        print(f"[Merge Dev] dev_pass_rate={m_dev['metrics']['dev_pass_rate']:.4f} fams={m_dev['family_scores']}")

        m_test_w1 = test_eval.evaluate_genome(
            merged_scored, cfg, tag_prefix="merge-test-w1", phase="eval", use_cache=False, root_field_baseline=root_test_w1["field_vectors"]
        )
        m_test_w2 = test_eval.evaluate_genome(
            merged_scored, cfg, tag_prefix="merge-test-w2", phase="eval", use_cache=False, root_field_baseline=root_test_w1["field_vectors"]
        )
        p2 = compute_pass2_and_flip_metrics(m_test_w1, m_test_w2)

        # Evaluate merged genome on 16 real Linux blastFoam transfer cases (mounting F4 + F2 + F6 skills!)
        real_records = []
        for r_task in real_16:
            # Expose merged F4/F2 skills cleanly under F7 transfer scope if F7 has no dedicated skill yet
            exec_r = run_hierarchical_task(
                bridge,
                r_task.task_prompt,
                r_task.broken_raw_files,
                "F4_grading_shock_cfl",
                merged_scored,
                cfg,
                tag=f"merge-{r_task.case_id}",
                phase="eval",
            )
            score_r = evaluate_real_transfer_response(
                r_task,
                exec_r["response_text"],
                reference_probe_metrics=real_refs.get(r_task.case_id),
            )
            real_records.append(score_r)

        passed_n = sum(1 for x in real_records if x["passed_closed_loop"])
        s["arms"]["Ours_pareto_merge"] = {
            "arm_id": "Ours_pareto_merge",
            "deployed_version_id": merged_scored.version_id,
            "parent_ids": list(merged_scored.parent_ids),
            "dev_metrics": m_dev["metrics"],
            "dev_family_scores": m_dev["family_scores"],
            "rounds_log": [{"round": 1, "parent": "+".join(merged_scored.parent_ids), "candidate": merged_scored.version_id, "accepted": True, "reason": "cross_trajectory_orthogonal_dag_merge"}],
            "merges_accepted": 1,
            "sim_inhibited_count": 0,
            "verifier_rejections": 0,
            "test_evaluation": summarize_layer_and_family(m_test_w1),
        }
        s["pass2_repeat"]["Ours_pareto_merge"] = p2
        s["real_16_transfer"]["Ours_pareto_merge"] = {
            "closed_loop_pass_rate": round(passed_n / len(real_16), 6),
            "passed_count": passed_n,
            "total_cases": len(real_16),
            "stage_rates": {
                st_k: round(sum(1 for x in real_records if x[st_k]) / len(real_16), 6)
                for st_k in ("S1_mesh_ok", "S2_setfields_ok", "S3_solver_converged", "S4_wave_monotonic", "S5_physics_fidelity")
            },
            "cases": real_records,
        }
        s_path.write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[Merge Done] test={m_test_w1['metrics']['test_pass_rate']:.4f}, pass2={p2['pass_squared']:.4f}, flip={p2['flip_rate']:.4f}, real16={passed_n}/16")
    finally:
        bridge.close()


if __name__ == "__main__":
    if "--run-merge" in sys.argv:
        run_pareto_archive_merge_eval()
    print_summary()
