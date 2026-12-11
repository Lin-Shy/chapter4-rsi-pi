"""Pre-verification & cryptographic manifest freezer for Chapter 4 v3 (`ch4-hierarchical-coevo-rsi-v3`).

Zero model API calls:
1. Verifies all 16 real `blastFoam` reference cases in isolated `/tmp/ch4-rsi-transfer-*` on `tencent_agent_4c8g`
   and writes `reference_real_probes_16.json`.
2. Checks zero `/tmp/ch4-rsi-transfer-*` residue and verifies Chapter 3 Web `ledger.json` SHA-256 is untouched.
3. Freezes `v3_frozen_manifest.json` binding `V_audit` SHA-256, 16 real solver reference hashes, and source code hashes.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cfd_rsi_v3 import PROTOCOL_ID
from cfd_rsi_v3.coevo_rsi_orchestrator import DEFAULT_MAX_OUTPUT_TOKENS, MAIN_AND_ABLATION_CONFIGS
from cfd_rsi_v3.hierarchical_benchmark import build_hierarchical_benchmark_120, compute_v3_vaudit_sha256
from cfd_rsi_v3.linux_real_transfer import (
    build_real_solver_transfer_16,
    evaluate_real_transfer_response,
    run_case_on_linux_tmp,
)

V3_DIR = Path(__file__).resolve().parent
PROBES_REF_PATH = V3_DIR / "reference_real_probes_16.json"
MANIFEST_PATH = V3_DIR / "v3_frozen_manifest.json"
EXPECTED_CH3_WEB_LEDGER_SHA = "2d5e4d6067122a86c2ba8ed93baae01de86cd99ad620bde2d6c1ca5b4130fe13"

FROZEN_CODE_FILES = (
    "cfd_rsi_v3/__init__.py",
    "cfd_rsi_v3/dag_sandbox.py",
    "cfd_rsi_v3/verifier_guard.py",
    "cfd_rsi_v3/pareto_tree.py",
    "cfd_rsi_v3/hierarchical_benchmark.py",
    "cfd_rsi_v3/linux_real_transfer.py",
    "cfd_rsi_v3/coevo_rsi_orchestrator.py",
    "cfd_rsi_v3/run_v3_study.py",
    "cfd_rsi_v3/pi_v3_bridge.mjs",
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_and_lock_real_16(ssh_host: str = "tencent_agent_4c8g") -> dict[str, dict]:
    real_tasks = build_real_solver_transfer_16()
    # First confirm an unrepaired broken case fails before blastFoam completion
    broken_probe = run_case_on_linux_tmp(real_tasks[0].broken_raw_files, ssh_host=ssh_host)
    if broken_probe.get("solver_ended_cleanly"):
        raise RuntimeError("Broken transfer case unexpectedly completed cleanly!")

    refs: dict[str, dict] = {}
    for t in real_tasks:
        res = evaluate_real_transfer_response(t, json.dumps(t.reference_repair), ssh_host=ssh_host)
        if not res["passed_closed_loop"]:
            raise RuntimeError(f"Real blastFoam reference failed on {t.case_id}: {res}")
        refs[t.case_id] = {
            "template_group": t.template_group,
            "peaks_pa": res["probe_peaks_pa"],
            "impulses_pa_s": res["probe_impulses_pa_s"],
        }
        print(f"[Real-16 OK] {t.case_id} ({t.template_group}) peaks={res['probe_peaks_pa']}")

    PROBES_REF_PATH.write_text(json.dumps(refs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Verify zero /tmp residue and untouched Chapter 3 Web ledger on Linux
    chk = subprocess.run(
        [
            "ssh",
            ssh_host,
            "ls -d /tmp/ch4-rsi-transfer-* 2>/dev/null | wc -l && sha256sum /home/agent/workspace/services/chapter3-web-20261123/model/ledger.json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    lines = [ln.strip() for ln in chk.stdout.strip().splitlines() if ln.strip()]
    tmp_leftover = int(lines[0])
    ch3_sha = lines[1].split()[0]
    if tmp_leftover != 0:
        raise RuntimeError(f"Found {tmp_leftover} leftover /tmp/ch4-rsi-transfer-* directories!")
    if ch3_sha != EXPECTED_CH3_WEB_LEDGER_SHA:
        raise RuntimeError(f"Chapter 3 Web ledger SHA mismatch: {ch3_sha}")
    print(f"[Linux Isolation OK] /tmp leftover=0, Ch3 Web ledger SHA={ch3_sha[:16]}... intact.")
    return refs


def main() -> None:
    if not PROBES_REF_PATH.is_file() or "--recompute-real16" in sys.argv:
        verify_and_lock_real_16()

    tasks_120 = build_hierarchical_benchmark_120()
    vaudit_sha = compute_v3_vaudit_sha256()

    manifest = {
        "protocol_id": PROTOCOL_ID,
        "base_model_locked": "deepseek-v4.1-flash",
        "max_output_tokens": DEFAULT_MAX_OUTPUT_TOKENS,
        "global_request_hard_cap": 3200,
        "tier1_offline_benchmark": {
            "total_tasks": len(tasks_120),
            "splits": {s: sum(1 for t in tasks_120 if t.split == s) for s in ("train", "dev", "test")},
            "test_verified_fields": sum(len(t.audit_reference) for t in tasks_120 if t.split == "test"),
            "vaudit_sha256": vaudit_sha,
        },
        "tier2_linux_real_solver_transfer": {
            "total_cases": 16,
            "reference_probes_file": "cfd_rsi_v3/reference_real_probes_16.json",
            "reference_probes_sha256": sha256_file(PROBES_REF_PATH),
        },
        "arms_preregistered": {
            k: {
                "mode": v.mode,
                "allow_code_skills": v.allow_code_skills,
                "allow_dag_composition": v.allow_dag_composition,
                "enable_verifier": v.enable_verifier,
                "enable_pareto_tree": v.enable_pareto_tree,
                "enable_sim": v.enable_sim,
                "proposal_temperature": v.proposal_temperature,
                "dev_call_budget": v.dev_call_budget,
                "max_rounds": v.max_rounds,
            }
            for k, v in MAIN_AND_ABLATION_CONFIGS.items()
        },
        "source_file_sha256": {rel: sha256_file(ROOT / rel) for rel in FROZEN_CODE_FILES},
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[Manifest Frozen] {MANIFEST_PATH} | V_audit={vaudit_sha[:16]}... | Real16={manifest['tier2_linux_real_solver_transfer']['reference_probes_sha256'][:16]}...")


if __name__ == "__main__":
    main()
