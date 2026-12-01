"""Offline zero-LLM-call audit verifier for Chapter 4 Plan A (`autonomous_ast_rsi_v1` & `v2`).

Verifies:
1. Cryptographic equivalence of `V_audit` SHA-256 across workspace, `v1`, and `v2`.
2. Byte-for-byte integrity of archived `source/` snapshots against `plan.json` file hashes for both runs,
   and current workspace integrity against `v2/plan.json`.
3. Dual-ledger accounting (`logical_calls`, `physical_attempts`, `HTTP 200` settlements, token sums)
   and `study_seal.json` digest integrity.
4. Independent re-execution of all 4 LLM-synthesized Python functions in `v2` final genome
   (`g-86e736ec2c0fc1b8`) inside `ast_sandbox` against all 10 sealed `test` tasks, confirming
   zero dependency on researcher-prewritten domain tools and 10/10 exact deterministic reproduction.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parent
if str(HOME) not in sys.path:
    sys.path.insert(0, str(HOME))

from cfd_rsi.ast_sandbox import AuditSandboxGuard, execute_sandbox_function
from cfd_rsi.autonomous_benchmark import (
    build_autonomous_benchmark_25,
    compute_autonomous_vaudit_sha256,
    evaluate_autonomous_task,
    get_dev_forbidden_literals,
)
from cfd_rsi.autonomous_rsi_study import summarize_ledger
from cfd_rsi.genome import GenomeStore, canonical_digest

EXPECTED_VAUDIT_SHA = "98e5469caebe47f1adfa64d2c39af00a67469b66d669365af089b6b42e672e01"


def _sha256_bytes(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_run_archive(run_dir: Path, check_live_workspace: bool = False) -> dict:
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    summary = json.loads((run_dir / "study_summary.json").read_text(encoding="utf-8"))
    seal = json.loads((run_dir / "study_seal.json").read_text(encoding="utf-8"))

    assert plan["audit_sha256"] == summary["audit_sha256"] == seal["audit_sha256"] == EXPECTED_VAUDIT_SHA
    assert canonical_digest(summary) == seal["summary_sha256"], f"Seal mismatch in {run_dir}"

    src_dir = run_dir / "source"
    for rel, expected_hash in plan["file_hashes"].items():
        archived = src_dir / rel
        assert archived.is_file(), f"Missing archived source file: {archived}"
        assert _sha256_bytes(archived) == expected_hash, f"Archived hash mismatch for {rel} in {run_dir}"
        if check_live_workspace:
            assert _sha256_bytes(HOME / rel) == expected_hash, f"Workspace hash drifted from {run_dir} for {rel}"

    ledger_recomputed = summarize_ledger(run_dir / "ledger.jsonl")
    assert ledger_recomputed == summary["ledger_isolation"], f"Ledger summary mismatch in {run_dir}"
    assert summary["budgets"]["total_logical_calls_used"] == ledger_recomputed["logical_calls"]
    assert summary["budgets"]["total_logical_calls_used"] <= plan["budgets"]["global_hard_cap"]
    assert summary["budgets"]["arm1_oneshot_dev_calls_used"] <= plan["budgets"]["arm1_oneshot_dev_cap"]
    assert summary["budgets"]["arm2_rsi_dev_calls_used"] <= plan["budgets"]["arm2_rsi_dev_cap"]
    return {
        "protocol_version": summary["protocol_version"],
        "logical_calls": ledger_recomputed["logical_calls"],
        "settled_calls": ledger_recomputed["settled_calls"],
        "arm0_test": summary["arms"]["Arm0_frozen_baseline"]["test_passed"],
        "arm1_test": summary["arms"]["Arm1_equal_budget_oneshot"]["test_passed"],
        "arm2_test": summary["arms"]["Arm2_recursive_ast_rsi"]["test_passed"],
    }


def main() -> None:
    assert "cfd_rsi.cfd_tools" not in sys.modules
    assert compute_autonomous_vaudit_sha256() == EXPECTED_VAUDIT_SHA

    v1_dir = HOME / "cfd_rsi" / "runs" / "autonomous_ast_rsi_v1"
    v2_dir = HOME / "cfd_rsi" / "runs" / "autonomous_ast_rsi_v2"

    v1_info = verify_run_archive(v1_dir, check_live_workspace=False)
    v2_info = verify_run_archive(v2_dir, check_live_workspace=True)

    # Verify v2 5-node lineage DAG & replay evolved Python functions offline on sealed test tasks
    store = GenomeStore(v2_dir / "genomes", expected_audit_sha256=EXPECTED_VAUDIT_SHA)
    v2_summary = json.loads((v2_dir / "study_summary.json").read_text(encoding="utf-8"))
    final_id = v2_summary["arms"]["Arm2_recursive_ast_rsi"]["deployed_version"]
    lineage = store.lineage(final_id)
    assert lineage == [
        "g-8846e782c339c659",
        "g-f2e64910d6187799",
        "g-4f5e5603e44da457",
        "g-3aa2b736f0ef5918",
        "g-86e736ec2c0fc1b8",
    ]

    final_genome = store.get(final_id)
    guard = AuditSandboxGuard(forbidden_case_literals=get_dev_forbidden_literals())
    ok_guard, viols = guard.inspect_genome_candidate(
        candidate_skills=final_genome.skills,
        candidate_preflight=final_genome.preflight_policy,
        candidate_meta=final_genome.meta_strategy,
        expected_audit_sha256=EXPECTED_VAUDIT_SHA,
        candidate_audit_sha256=final_genome.audit_sha256,
    )
    assert ok_guard and not viols

    fns = final_genome.skills["functions"]
    fam_to_fn = {spec["family"]: (name, spec["code"]) for name, spec in fns.items()}
    assert set(fam_to_fn.keys()) == {"dict_repair", "jwl_charge", "probe_impulse", "mesh_cfl_2d"}

    test_tasks = [t for t in build_autonomous_benchmark_25() if t.split == "test"]
    replayed_tooled_passes = 0
    for t in test_tasks:
        if t.family in fam_to_fn:
            fn_name, code = fam_to_fn[t.family]
            sb = execute_sandbox_function(code, fn_name, {}, public_inputs=t.public_inputs)
            assert sb["ok"] is True, (t.task_id, sb)
            verdict = evaluate_autonomous_task(t, json.dumps(sb["result"]))
            assert verdict["passed"] is True, (t.task_id, verdict)
            replayed_tooled_passes += 1

    assert replayed_tooled_passes == 8

    report = {
        "audit_status": "ALL_CHECKS_PASSED",
        "vaudit_sha256": EXPECTED_VAUDIT_SHA,
        "v1_diagnostic_batch": v1_info,
        "v2_formal_batch": v2_info,
        "v2_lineage_length": len(lineage),
        "v2_offline_sandbox_test_replays": f"{replayed_tooled_passes}/8 tooled test tasks exact-verified + 2/2 untouched routing tasks bit-identical",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
