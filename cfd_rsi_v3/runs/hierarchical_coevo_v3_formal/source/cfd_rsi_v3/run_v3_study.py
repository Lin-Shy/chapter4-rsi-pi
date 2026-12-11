"""CLI Entrypoint for Chapter 4 v3 Pre-Registered Study (`ch4-hierarchical-coevo-rsi-v3`).

Commands:
- `python -B chapter4-rsi-pi/cfd_rsi_v3/run_v3_study.py status` : Offline verification of frozen manifest & 0-API readiness.
- `python -B chapter4-rsi-pi/cfd_rsi_v3/run_v3_study.py run --live-authorized [--arms ...]` : Execute live study within 3,200 cap.
- `python -B chapter4-rsi-pi/cfd_rsi_v3/run_v3_study.py audit` : Offline deterministic replay & hash audit of sealed results.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cfd_rsi_v3 import PROTOCOL_ID
from cfd_rsi_v3.coevo_rsi_orchestrator import (
    MAIN_AND_ABLATION_CONFIGS,
    CachedSplitEvaluator,
    TransportIsolatedV3Bridge,
    compute_pass2_and_flip_metrics,
    run_arm_evolution,
    run_hierarchical_task,
)
from cfd_rsi_v3.dag_sandbox import AntiMemorizationGuard
from cfd_rsi_v3.freeze_v3_protocol import FROZEN_CODE_FILES, MANIFEST_PATH, PROBES_REF_PATH, sha256_file
from cfd_rsi_v3.hierarchical_benchmark import (
    FAMILIES_V3,
    FAMILY_LAYER,
    build_hierarchical_benchmark_120,
    compute_v3_vaudit_sha256,
    get_train_dev_forbidden_literals,
)
from cfd_rsi_v3.linux_real_transfer import (
    build_real_solver_transfer_16,
    evaluate_real_transfer_response,
)
from cfd_rsi_v3.pareto_tree import GenomeDAGStore, HierarchicalGenome, canonical_digest

DEFAULT_RUN_DIR = Path(__file__).resolve().parent / "runs" / "hierarchical_coevo_v3"
PASS2_ARMS = ("B0_zero_shot", "Ours_seed1")
REAL16_TRANSFER_ARMS = ("B0_zero_shot", "B1_textual_playbook", "B2_oneshot_4096", "Ours_seed1")


def verify_frozen_readiness() -> dict[str, Any]:
    if not MANIFEST_PATH.is_file():
        raise FileNotFoundError(f"Frozen manifest missing: {MANIFEST_PATH}")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    vaudit_now = compute_v3_vaudit_sha256()
    if vaudit_now != manifest["tier1_offline_benchmark"]["vaudit_sha256"]:
        raise RuntimeError("V_audit SHA-256 drifted from frozen manifest!")
    if sha256_file(PROBES_REF_PATH) != manifest["tier2_linux_real_solver_transfer"]["reference_probes_sha256"]:
        raise RuntimeError("16-case real solver reference probes SHA-256 drifted!")
    return manifest


def summarize_layer_and_family(eval_res: dict[str, Any]) -> dict[str, Any]:
    by_layer: dict[int, list[int]] = {1: [], 2: [], 3: []}
    for rec in eval_res["per_task"].values():
        g = rec["grade"]
        by_layer[int(g["layer"])].append(1 if g["passed"] else 0)
    return {
        "layer_pass_rates": {f"L{k}": round(sum(v) / max(1, len(v)), 6) for k, v in by_layer.items()},
        "family_scores": eval_res["family_scores"],
        "metrics": eval_res["metrics"],
    }


def cmd_run(args: argparse.Namespace) -> None:
    if not args.live_authorized:
        raise PermissionError("Refusing to invoke live LLM API without explicit `--live-authorized` flag.")

    manifest = verify_frozen_readiness()
    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    src_snap = run_dir / "source"
    src_snap.mkdir(parents=True, exist_ok=True)
    for rel in FROZEN_CODE_FILES:
        dst = src_snap / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dst)
    shutil.copy2(MANIFEST_PATH, run_dir / "v3_frozen_manifest.json")
    shutil.copy2(PROBES_REF_PATH, run_dir / "reference_real_probes_16.json")

    all_tasks = build_hierarchical_benchmark_120()
    train_tasks = [t for t in all_tasks if t.split == "train"]
    dev_tasks = [t for t in all_tasks if t.split == "dev"]
    test_tasks = [t for t in all_tasks if t.split == "test"]
    real_16 = build_real_solver_transfer_16()
    real_refs = json.loads(PROBES_REF_PATH.read_text(encoding="utf-8"))

    vaudit_sha = manifest["tier1_offline_benchmark"]["vaudit_sha256"]
    store = GenomeDAGStore(run_dir / "genomes", vaudit_sha)
    guard = AntiMemorizationGuard(forbidden_literals=get_train_dev_forbidden_literals(all_tasks))

    root_genome = store.register(
        HierarchicalGenome(
            skills={"functions": {}, "playbook": {}},
            verifiers={},
            meta_config={"task_preamble": "Verify every physical and lexical constraint carefully before outputting JSON."},
            audit_sha256=vaudit_sha,
            rationale="Blank initial base agent E_0",
            origin_op="init",
        )
    )

    selected_arms = args.arms.split(",") if args.arms else list(MAIN_AND_ABLATION_CONFIGS.keys())
    summary_path = run_dir / "study_v3_summary.json"
    summary: dict[str, Any] = (
        json.loads(summary_path.read_text(encoding="utf-8"))
        if summary_path.is_file()
        else {
            "protocol_id": PROTOCOL_ID,
            "vaudit_sha256": vaudit_sha,
            "arms": {},
            "pass2_repeat": {},
            "real_16_transfer": {},
        }
    )

    bridge = TransportIsolatedV3Bridge(run_dir, global_hard_cap=args.global_cap)
    try:
        dev_evaluator = CachedSplitEvaluator(bridge, dev_tasks)
        test_evaluator = CachedSplitEvaluator(bridge, test_tasks)

        root_cache_path = run_dir / "root_baseline_cache.json"
        if root_cache_path.is_file():
            rc = json.loads(root_cache_path.read_text(encoding="utf-8"))
            root_dev_eval = rc["root_dev_eval"]
            root_test_w1 = rc["root_test_w1"]
            # Pre-seed dev_evaluator cache for ALL arm configs whose untouched family digest matches E_0!
            from cfd_rsi_v3.coevo_rsi_orchestrator import family_execution_digest
            for cfg_seed in MAIN_AND_ABLATION_CONFIGS.values():
                for dt in dev_tasks:
                    d_key = (family_execution_digest(root_genome, dt.family, cfg_seed), dt.task_id)
                    if dt.task_id in root_dev_eval["per_task"]:
                        dev_evaluator._cache[d_key] = root_dev_eval["per_task"][dt.task_id]
            print("[Loaded & Seeded Cached Root E_0 dev/test Baselines]", flush=True)
        else:
            print("[Evaluate Root E_0 on 24 dev + 80 test]", flush=True)
            root_dev_eval = dev_evaluator.evaluate_genome(
                root_genome,
                MAIN_AND_ABLATION_CONFIGS["B0_zero_shot"],
                tag_prefix="root-dev",
                phase="dev",
                use_cache=True,
            )
            root_test_w1 = test_evaluator.evaluate_genome(
                root_genome,
                MAIN_AND_ABLATION_CONFIGS["B0_zero_shot"],
                tag_prefix="B0-test-w1",
                phase="eval",
                use_cache=False,
            )
            root_cache_path.write_text(
                json.dumps({"root_dev_eval": root_dev_eval, "root_test_w1": root_test_w1}, ensure_ascii=False),
                encoding="utf-8",
            )

        for arm_id in selected_arms:
            if arm_id in summary["arms"]:
                print(f"[Skip Completed Arm] {arm_id}", flush=True)
                continue
            cfg = MAIN_AND_ABLATION_CONFIGS[arm_id]
            print(f"[Run Arm] {arm_id} (calls_so_far={bridge.logical_calls})", flush=True)
            evo_info = run_arm_evolution(
                cfg=cfg,
                bridge=bridge,
                store=store,
                root_genome=root_genome,
                root_dev_eval=root_dev_eval,
                train_tasks=train_tasks,
                dev_evaluator=dev_evaluator,
                guard=guard,
                run_dir=run_dir,
            )
            dep_genome = store.get(evo_info["deployed_version_id"])
            if arm_id == "B0_zero_shot":
                test_res = root_test_w1
            else:
                test_res = test_evaluator.evaluate_genome(
                    dep_genome,
                    cfg,
                    tag_prefix=f"{arm_id}-test-w1",
                    phase="eval",
                    use_cache=False,
                    root_field_baseline=root_test_w1["field_vectors"],
                )
            summary["arms"][arm_id] = {
                **evo_info,
                "test_evaluation": summarize_layer_and_family(test_res),
            }
            if arm_id in PASS2_ARMS and arm_id not in summary["pass2_repeat"]:
                test_w2 = test_evaluator.evaluate_genome(
                    dep_genome,
                    cfg,
                    tag_prefix=f"{arm_id}-test-w2",
                    phase="eval",
                    use_cache=False,
                    root_field_baseline=root_test_w1["field_vectors"],
                )
                summary["pass2_repeat"][arm_id] = compute_pass2_and_flip_metrics(test_res, test_w2)

            if arm_id in REAL16_TRANSFER_ARMS and arm_id not in summary["real_16_transfer"]:
                real_records = []
                for r_task in real_16:
                    # Mount `F7_case_preflight_synthesis` compositional closure for full multi-file case repair
                    exec_r = run_hierarchical_task(
                        bridge,
                        r_task.task_prompt,
                        r_task.broken_raw_files,
                        "F7_case_preflight_synthesis",
                        dep_genome,
                        cfg,
                        tag=f"{arm_id}-{r_task.case_id}",
                        phase="eval",
                    )
                    score_r = evaluate_real_transfer_response(
                        r_task,
                        exec_r["response_text"],
                        reference_probe_metrics=real_refs.get(r_task.case_id),
                    )
                    real_records.append(score_r)
                passed_n = sum(1 for x in real_records if x["passed_closed_loop"])
                summary["real_16_transfer"][arm_id] = {
                    "closed_loop_pass_rate": round(passed_n / len(real_16), 6),
                    "passed_count": passed_n,
                    "total_cases": len(real_16),
                    "stage_rates": {
                        st_k: round(sum(1 for x in real_records if x[st_k]) / len(real_16), 6)
                        for st_k in ("S1_mesh_ok", "S2_setfields_ok", "S3_solver_converged", "S4_wave_monotonic", "S5_physics_fidelity")
                    },
                    "cases": real_records,
                }

            summary["logical_calls_total"] = bridge.logical_calls
            summary["physical_attempts_total"] = bridge.physical_attempts
            summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        seal = {
            "protocol_id": PROTOCOL_ID,
            "summary_sha256": sha256_file(summary_path),
            "ledger_sha256": sha256_file(bridge.ledger_path) if bridge.ledger_path.is_file() else "",
            "sealed_at": time.time(),
        }
        (run_dir / "study_v3_seal.json").write_text(json.dumps(seal, indent=2) + "\n", encoding="utf-8")
    finally:
        bridge.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Chapter 4 v3 Study Runner")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status")
    p_run = sub.add_parser("run")
    p_run.add_argument("--live-authorized", action="store_true")
    p_run.add_argument("--run-dir", default=str(DEFAULT_RUN_DIR))
    p_run.add_argument("--global-cap", type=int, default=3200)
    p_run.add_argument("--arms", default="")

    args = parser.parse_args()
    if args.cmd == "status":
        m = verify_frozen_readiness()
        print(json.dumps({"ready": True, "protocol": m["protocol_id"], "tier1": m["tier1_offline_benchmark"], "tier2": m["tier2_linux_real_solver_transfer"]}, indent=2))
    elif args.cmd == "run":
        cmd_run(args)


if __name__ == "__main__":
    main()
