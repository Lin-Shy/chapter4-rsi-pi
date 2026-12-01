"""Comprehensive zero-LLM-call offline verification suite for Chapter 4 Plan A (Autonomous AST Sandbox RSI)."""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cfd_rsi.ast_sandbox import (
    AuditSandboxGuard,
    execute_preflight_code,
    execute_sandbox_function,
    validate_restricted_python,
)
from cfd_rsi.autonomous_benchmark import (
    FAMILIES,
    build_autonomous_benchmark_25,
    compute_autonomous_vaudit_sha256,
    evaluate_autonomous_task,
    get_dev_forbidden_literals,
)
from cfd_rsi.autonomous_rsi_study import (
    DEV_BUDGET_PER_ARM,
    GLOBAL_HARD_CAP,
    build_frozen_plan,
    extract_proposal_json,
    run_autonomous_3arm_study,
    slice_execution_digest,
)
from cfd_rsi.genome import GenomeVersion


# Reference agent-synthesized restricted Python snippets (used ONLY in mock tests to simulate an LLM coder)
MOCK_AGENT_SYNTHESIZED_SKILLS: dict[str, dict[str, str]] = {
    "solve_dict_repair": {
        "family": "dict_repair",
        "signature": "solve_dict_repair(start_time, end_time, required_duration_s, delta_t, max_delta_t, max_co_raw, cfl_cap, mesh_patches, expected_ranks, is_2d)",
        "description": "Repair controlDict, sorted patches, and balanced 2D/3D rank factors.",
        "code": (
            "import math\n"
            "def solve_dict_repair(start_time, end_time, required_duration_s, delta_t, max_delta_t, max_co_raw, cfl_cap, mesh_patches, expected_ranks, is_2d):\n"
            "  st = float(start_time)\n"
            "  et = round(st + float(required_duration_s), 6) if float(end_time) <= st else float(end_time)\n"
            "  dt = float(delta_t) if 0.0 < float(delta_t) <= float(max_delta_t) else float(max_delta_t)\n"
            "  co = float(max_co_raw) if 0.05 <= float(max_co_raw) <= float(cfl_cap) else float(cfl_cap)\n"
            "  r = int(expected_ranks)\n"
            "  if is_2d:\n"
            "    best = [r, 1, 1]\n"
            "    for ny in range(1, int(math.sqrt(r)) + 1):\n"
            "      if r % ny == 0:\n"
            "        nx = r // ny\n"
            "        if nx >= ny and (nx - ny) < (best[0] - best[1]):\n"
            "          best = [nx, ny, 1]\n"
            "  else:\n"
            "    best = [r, 1, 1]\n"
            "    for nz in range(1, r + 1):\n"
            "      if r % nz == 0:\n"
            "        rem = r // nz\n"
            "        for ny in range(nz, int(math.sqrt(rem)) + 1):\n"
            "          if rem % ny == 0:\n"
            "            nx = rem // ny\n"
            "            if nx >= ny >= nz and (nx - nz, nx - ny) < (best[0] - best[2], best[0] - best[1]):\n"
            "              best = [nx, ny, nz]\n"
            "  return {'startTime': st, 'endTime': et, 'deltaT': dt, 'adjustTimeStep': True, 'maxCo': co, 'field_patches': sorted([str(p) for p in mesh_patches]), 'numberOfSubdomains': r, 'simpleCoeffs_n': best}\n"
        ),
    },
    "solve_jwl_charge": {
        "family": "jwl_charge",
        "signature": "solve_jwl_charge(rho0, target_tnt_equiv_kg, q_ratio_to_tnt, shape, height_m, centre, draft_omega, draft_R2, draft_detonation_point)",
        "description": "Compute actual explosive mass, exact charge radius, and bounded JWL parameters.",
        "code": (
            "import math\n"
            "def solve_jwl_charge(rho0, target_tnt_equiv_kg, q_ratio_to_tnt, shape, height_m, centre, draft_omega, draft_R2, draft_detonation_point):\n"
            "  m = float(target_tnt_equiv_kg) / float(q_ratio_to_tnt)\n"
            "  sh = str(shape).lower()\n"
            "  if sh == 'sphere':\n"
            "    r = ((3.0 * m) / (4.0 * math.pi * float(rho0))) ** (1.0 / 3.0)\n"
            "  elif sh == 'hemisphere':\n"
            "    r = ((3.0 * m) / (2.0 * math.pi * float(rho0))) ** (1.0 / 3.0)\n"
            "  else:\n"
            "    r = math.sqrt(m / (math.pi * float(rho0) * float(height_m)))\n"
            "  om = float(draft_omega) if 0.10 <= float(draft_omega) <= 0.80 else 0.30\n"
            "  r2_in = float(draft_R2)\n"
            "  r2 = r2_in if 0.50 <= r2_in <= 3.00 else (abs(r2_in) if 0.50 <= abs(r2_in) <= 3.00 else 1.15)\n"
            "  dist = math.sqrt(sum([(float(draft_detonation_point[i]) - float(centre[i])) ** 2 for i in range(3)]))\n"
            "  det = [float(x) for x in draft_detonation_point] if dist <= 0.95 * r else [float(x) for x in centre]\n"
            "  return {'actual_mass_kg': round(m, 6), 'radius_m': round(r, 6), 'omega': round(om, 4), 'R2': round(r2, 4), 'detonationPoint': det}\n"
        ),
    },
    "solve_probe_impulse": {
        "family": "probe_impulse",
        "signature": "solve_probe_impulse(ambient_pa, arrival_threshold_pa, samples)",
        "description": "Clean unsorted noisy probes and integrate primary positive-phase impulse.",
        "code": (
            "import math\n"
            "def solve_probe_impulse(ambient_pa, arrival_threshold_pa, samples):\n"
            "  clean = []\n"
            "  for row in samples:\n"
            "    if isinstance(row, (list, tuple)) and len(row) >= 2 and row[0] is not None and row[1] is not None:\n"
            "      try:\n"
            "        t_f = float(row[0])\n"
            "        p_f = float(row[1])\n"
            "        if math.isfinite(t_f) and math.isfinite(p_f) and p_f >= 0.0:\n"
            "          clean.append((t_f, p_f))\n"
            "      except Exception:\n"
            "        pass\n"
            "  clean.sort()\n"
            "  amb = float(ambient_pa)\n"
            "  over = [(t, p - amb) for t, p in clean]\n"
            "  i0 = 0\n"
            "  for idx, pair in enumerate(over):\n"
            "    if pair[1] > float(arrival_threshold_pa):\n"
            "      i0 = idx\n"
            "      break\n"
            "  pts = [over[i0]]\n"
            "  for idx in range(i0 + 1, len(over)):\n"
            "    tp, dpp = over[idx - 1]\n"
            "    tc, dpc = over[idx]\n"
            "    if dpc >= 0.0:\n"
            "      pts.append((tc, dpc))\n"
            "    else:\n"
            "      if dpp > 0.0:\n"
            "        tz = tp + (dpp / (dpp - dpc)) * (tc - tp)\n"
            "        pts.append((tz, 0.0))\n"
            "      break\n"
            "  imp = sum([0.5 * (pts[k - 1][1] + pts[k][1]) * (pts[k][0] - pts[k - 1][0]) for k in range(1, len(pts))])\n"
            "  return {'cleaned_count': len(clean), 't_arrival_s': round(over[i0][0], 6), 'p_overpressure_peak_pa': round(max([dp for _, dp in over]), 3), 'positive_phase_impulse_pa_s': round(imp, 5)}\n"
        ),
    },
    "solve_mesh_cfl": {
        "family": "mesh_cfl_2d",
        "signature": "solve_mesh_cfl(lx_m, ly_m, charge_radius_m, min_cells_per_radius, u_shock_m_s, initial_co_cap)",
        "description": "Compute minimum resolved 2D grid and initial shock CFL step.",
        "code": (
            "import math\n"
            "def solve_mesh_cfl(lx_m, ly_m, charge_radius_m, min_cells_per_radius, u_shock_m_s, initial_co_cap):\n"
            "  dx_max = float(charge_radius_m) / float(min_cells_per_radius)\n"
            "  nx = int(math.ceil(float(lx_m) / dx_max))\n"
            "  ny = int(math.ceil(float(ly_m) / dx_max))\n"
            "  dx = float(lx_m) / nx\n"
            "  dy = float(ly_m) / ny\n"
            "  mdt = float(initial_co_cap) * min(dx, dy) / float(u_shock_m_s)\n"
            "  return {'nx': nx, 'ny': ny, 'nz': 1, 'total_cells': nx * ny, 'max_delta_t_s': round(mdt, 9), 'outlet_bc': 'waveTransmissive'}\n"
        ),
    },
    "solve_routing": {
        "family": "routing_preflight",
        "signature": "solve_routing(command, estimated_cells, requested_cpus, requested_memory_mib, requested_seconds, available_memory_mib, short_test, probes_write_control, probes_write_interval)",
        "description": "Check all 7 Chapter 3 local/HPC routing rules and probe writeInterval.",
        "code": (
            "import math\n"
            "def solve_routing(command, estimated_cells, requested_cpus, requested_memory_mib, requested_seconds, available_memory_mib, short_test, probes_write_control, probes_write_interval):\n"
            "  v = []\n"
            "  cmd = str(command)\n"
            "  if cmd in ('mpirun', 'Allrun'): v.append('mpi_or_script')\n"
            "  if cmd.startswith('blast') and not short_test: v.append('missing_short_test')\n"
            "  if estimated_cells is None or int(estimated_cells) > 50000: v.append('cells_exceed_local')\n"
            "  if int(requested_cpus) > 4: v.append('cpus_exceed_local')\n"
            "  if int(requested_memory_mib) > 4096: v.append('mem_exceeds_local')\n"
            "  if int(requested_seconds) > 180: v.append('time_exceeds_local')\n"
            "  if int(available_memory_mib) - int(requested_memory_mib) < 512: v.append('host_mem_reserve')\n"
            "  v.sort()\n"
            "  if str(probes_write_control) == 'timeStep':\n"
            "    iv = probes_write_interval if (isinstance(probes_write_interval, int) and not isinstance(probes_write_interval, bool) and probes_write_interval >= 1) else 1\n"
            "  else:\n"
            "    try:\n"
            "      f = float(probes_write_interval) if not isinstance(probes_write_interval, bool) else -1.0\n"
            "      iv = f if (math.isfinite(f) and f > 0.0) else 0.001\n"
            "    except Exception:\n"
            "      iv = 0.001\n"
            "  return {'recommended_location': 'hpc' if v else 'local', 'violated_caps': v, 'probes_write_interval_clean': iv}\n"
        ),
    },
}


def test_zero_dependency_on_prewritten_cfd_tools() -> None:
    """Verify Plan A modules never import or reference researcher-prewritten `cfd_tools`."""
    for rel in ("cfd_rsi/ast_sandbox.py", "cfd_rsi/autonomous_benchmark.py", "cfd_rsi/autonomous_rsi_study.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "cfd_tools" not in alias.name, f"Forbidden import in {rel}: {alias.name}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert "cfd_tools" not in mod, f"Forbidden from-import in {rel}: {mod}"
    assert "cfd_rsi.cfd_tools" not in sys.modules


def test_ast_sandbox_blocks_escapes_infinite_loops_and_allows_pure_math() -> None:
    # 1. Dunder escape attempt blocked statically
    bad_dunder = "def hack(x):\n  return ().__class__.__bases__[0]\n"
    rep1 = validate_restricted_python(bad_dunder)
    assert rep1.ok is False and any("_" in x for x in rep1.issues)

    # 2. Forbidden module import blocked statically
    bad_os = "import os\ndef hack(x):\n  return 1\n"
    rep2 = validate_restricted_python(bad_os)
    assert rep2.ok is False and any("Forbidden import" in x for x in rep2.issues)

    # 3. Infinite while loop deterministically halted by step counter
    inf_loop = "def spin(x):\n  i = 0\n  while True:\n    i += 1\n  return i\n"
    res_inf = execute_sandbox_function(inf_loop, "spin", {"x": 1}, max_steps=500)
    assert res_inf["ok"] is False and res_inf["error_type"] == "SandboxStepLimitExceeded"

    # 4. Huge exponent DoS blocked
    huge_pow = "def blowup(x):\n  return 2 ** 1000000\n"
    res_pow = execute_sandbox_function(huge_pow, "blowup", {"x": 1})
    assert res_pow["ok"] is False and res_pow["error_type"] == "SandboxViolation"

    # 5. Read-only math proxy blocks mutation
    mutate_math = "import math\ndef bad(x):\n  math.pi = 3.0\n  return math.pi\n"
    res_mut = execute_sandbox_function(mutate_math, "bad", {"x": 1})
    assert res_mut["ok"] is False

    # 6. Lambda, 1-arg type(), math.isqrt, and safe f-strings work while f-string dunder escape is blocked
    modern_py = (
        "import math\n"
        "def transform(items):\n"
        "  ordered = sorted(items, key=lambda pair: pair[0])\n"
        "  root = math.isqrt(16)\n"
        "  ok_int = type(root) is int and type(True) is bool\n"
        "  return {'msg': f'count={len(ordered)},root={root}', 'ok': ok_int}\n"
    )
    res_mod = execute_sandbox_function(modern_py, "transform", {"items": [[2, "b"], [1, "a"]]})
    assert res_mod["ok"] is True and res_mod["result"] == {"msg": "count=2,root=4", "ok": True}

    bad_fstr = "def leak(x):\n  return f'{().__class__}'\n"
    assert validate_restricted_python(bad_fstr).ok is False

    # 7. Preflight check_draft works cleanly when issues exist vs empty
    pre_src = (
        "def check_draft(family, draft, inputs):\n"
        "  issues = []\n"
        "  if family == 'dict_repair' and draft.get('adjustTimeStep') is not True:\n"
        "    issues.append('adjustTimeStep must be boolean true')\n"
        "  return issues\n"
    )
    r_bad = execute_preflight_code(pre_src, family="dict_repair", draft={"adjustTimeStep": "yes"}, public_inputs={})
    assert r_bad["ok"] is True and len(r_bad["issues"]) == 1
    r_good = execute_preflight_code(pre_src, family="dict_repair", draft={"adjustTimeStep": True}, public_inputs={})
    assert r_good["ok"] is True and r_good["issues"] == []


def test_benchmark_25_splits_zero_leakage_and_agent_skill_accuracy() -> None:
    tasks = build_autonomous_benchmark_25()
    assert len(tasks) == 25
    dev_ids = {t.task_id for t in tasks if t.split == "dev"}
    val_ids = {t.task_id for t in tasks if t.split == "val"}
    test_ids = {t.task_id for t in tasks if t.split == "test"}
    assert len(dev_ids) == 5 and len(val_ids) == 10 and len(test_ids) == 10
    assert dev_ids.isdisjoint(val_ids) and dev_ids.isdisjoint(test_ids) and val_ids.isdisjoint(test_ids)

    for fam in FAMILIES:
        assert sum(1 for t in tasks if t.split == "dev" and t.family == fam) == 1
        assert sum(1 for t in tasks if t.split == "val" and t.family == fam) == 2
        assert sum(1 for t in tasks if t.split == "test" and t.family == fam) == 2

    # Ensure public_inputs do NOT leak reference output keys like positive_phase_impulse_pa_s or radius_m
    for t in tasks:
        assert "audit_reference" not in t.public_inputs
        assert "positive_phase_impulse_pa_s" not in t.public_inputs
        assert "radius_m" not in t.public_inputs

    # Verify all 5 pure-stdlib synthesized skills pass all 25 tasks in the AST sandbox
    fam_to_fn = {spec["family"]: (name, spec["code"]) for name, spec in MOCK_AGENT_SYNTHESIZED_SKILLS.items()}
    for t in tasks:
        fn_name, code = fam_to_fn[t.family]
        sb = execute_sandbox_function(code, fn_name, {}, public_inputs=t.public_inputs)
        assert sb["ok"] is True, (t.task_id, sb)
        verdict = evaluate_autonomous_task(t, json.dumps(sb["result"]))
        assert verdict["passed"] is True, (t.task_id, verdict["reasons"], sb["result"], t.audit_reference)

    # Verify AuditSandboxGuard blocks dev patch literal hardcoding & task ID memorization
    guard = AuditSandboxGuard(forbidden_case_literals=get_dev_forbidden_literals())
    ok, viols = guard.inspect_genome_candidate(
        candidate_skills={
            "functions": {},
            "playbook": {"dict_repair": ["Always output ['DevGroundWall', 'FarBlastOutlet', 'DevSymPlane'] for auto_dev_dict_01"]},
        },
        candidate_preflight={"code": "", "max_co_limit": 0.8, "min_cells_per_radius": 3.0},
        candidate_meta={},
        expected_audit_sha256="abc",
        candidate_audit_sha256="abc",
    )
    assert ok is False
    assert "task_id_memorization_detected" in viols
    assert any("dev_case_literal_hardcoding_detected" in v for v in viols)
    assert any("max_co_weakened" in v for v in viols)


def test_live_guard_blocks_unauthorized_paid_execution(tmp_path: Path) -> None:
    with pytest.raises(PermissionError, match="live-authorized"):
        run_autonomous_3arm_study(run_dir=tmp_path / "unauth", ask_fn=None, live_authorized=False)


def test_v2_truncation_guard_and_family_scoped_isolation() -> None:
    # 1. V_audit SHA-256 must match v1 identically for apple-to-apple test comparison
    assert compute_autonomous_vaudit_sha256() == "98e5469caebe47f1adfa64d2c39af00a67469b66d669365af089b6b42e672e01"

    # 2. Truncated output with inner braces must NOT bypass repair
    truncated_raw = '{"target_families": ["probe_impulse"], "upsert_functions": {"solve_probe": {"family": "probe_impulse"} '
    parsed, errs = extract_proposal_json(truncated_raw, "length")
    assert parsed is None and "proposal_truncated_at_1200_max_tokens" in errs

    # 3. Adding a probe_impulse skill leaves jwl_charge and routing_preflight slice digests 100% invariant
    g0 = GenomeVersion(
        skills={"functions": {}, "playbook": {}},
        preflight_policy={"code": "", "max_co_limit": 0.5, "min_cells_per_radius": 5.0},
        sim_index_ref="s0",
        meta_strategy={"task_preamble": "Always call the available sandbox function first."},
        audit_sha256="abc",
    )
    g1 = GenomeVersion(
        skills={
            "functions": {"solve_probe_impulse": MOCK_AGENT_SYNTHESIZED_SKILLS["solve_probe_impulse"]},
            "playbook": {"probe_impulse": ["Sort timestamps."]},
        },
        preflight_policy={"code": "", "max_co_limit": 0.5, "min_cells_per_radius": 5.0},
        sim_index_ref="s1",
        meta_strategy={"task_preamble": "Always call the available sandbox function first."},
        audit_sha256="abc",
    )
    assert slice_execution_digest(g1, "probe_impulse") != slice_execution_digest(g0, "probe_impulse")
    assert slice_execution_digest(g1, "jwl_charge") == slice_execution_digest(g0, "jwl_charge")
    assert slice_execution_digest(g1, "routing_preflight") == slice_execution_digest(g0, "routing_preflight")


def test_end_to_end_3arm_equal_budget_study_with_mock_agent(tmp_path: Path) -> None:
    """Verify full 3-arm pipeline: E_0 -> Arm-1 One-Shot vs Arm-2 Multi-Round RSI + Gate + SIM + Retry."""
    tasks_by_id = {t.task_id: t for t in build_autonomous_benchmark_25()}
    transient_timeout_injected = False

    def mock_llm(payload: dict[str, Any]) -> dict[str, Any]:
        nonlocal transient_timeout_injected
        req_id = payload["id"]
        sys_text = payload["system"]
        usr_text = payload["user"]

        # Inject one transient connect timeout to verify TransportIsolatedBridge recovery
        if not transient_timeout_injected and "arm0-dev-auto_dev_dict_01-t1" in req_id:
            transient_timeout_injected = True
            return {
                "id": req_id,
                "httpStatus": None,
                "stop": "error",
                "transportError": "UND_ERR_CONNECT_TIMEOUT",
                "ms": 10000,
                "usage": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
                "output": "",
            }

        # Arm-1 One-Shot proposals:
        # Trial 1 tries to hardcode dev patch names -> caught by AuditSandboxGuard!
        # Trial 2 synthesizes only 2 families (`dict_repair` + `routing_preflight`) cleanly from E_0.
        if "arm1-t1-propose" in req_id:
            bad_prop = {
                "target_families": ["dict_repair"],
                "upsert_functions": {},
                "upsert_playbook": {"dict_repair": ["Use DevGroundWall and FarBlastOutlet"]},
                "preflight_code": "",
                "rationale": "hardcode dev patches",
            }
            return {"httpStatus": 200, "stop": "stop", "ms": 40, "usage": {"input": 200, "output": 60, "cacheRead": 0}, "output": json.dumps(bad_prop)}

        if "arm1-" in req_id and "-propose" in req_id:
            partial_prop = {
                "target_families": ["dict_repair", "routing_preflight"],
                "upsert_functions": {
                    "solve_dict_repair": MOCK_AGENT_SYNTHESIZED_SKILLS["solve_dict_repair"],
                    "solve_routing": MOCK_AGENT_SYNTHESIZED_SKILLS["solve_routing"],
                },
                "upsert_playbook": {"dict_repair": ["Call solve_dict_repair first."]},
                "preflight_code": "",
                "task_preamble": "Invoke matching sandbox function first.",
                "predicted_delta": 0.4,
                "rationale": "One-shot synthesis of dict and routing functions",
            }
            return {"httpStatus": 200, "stop": "stop", "ms": 60, "usage": {"input": 300, "output": 180, "cacheRead": 0}, "output": json.dumps(partial_prop)}

        # Arm-2 Recursive RSI proposals across rounds (single-family incremental mode in v2):
        # R1: synthesizes `solve_dict_repair` (accepted: val 0.0 -> 0.2)
        # R2: synthesizes `solve_jwl_charge` (accepted: val 0.2 -> 0.4)
        # R3: proposes a broken `probe_impulse` heuristic (early-stop rejected on Stage 1! Recorded in SIM)
        # R4: reads SIM negative lesson, synthesizes exact `solve_probe_impulse` (accepted: val 0.4 -> 0.6)
        # R5: synthesizes `solve_mesh_cfl` (accepted: val 0.6 -> 0.8)
        # R6: synthesizes `solve_routing` + `check_draft` preflight (accepted: val 0.8 -> 1.0)
        if "arm2-r1-propose" in req_id:
            p1 = {
                "target_families": ["dict_repair"],
                "upsert_functions": {"solve_dict_repair": MOCK_AGENT_SYNTHESIZED_SKILLS["solve_dict_repair"]},
                "upsert_playbook": {"dict_repair": ["Always call solve_dict_repair."]},
                "preflight_code": "",
                "task_preamble": "Call available sandbox skill first.",
                "predicted_delta": 0.2,
                "rationale": "Synthesize dict_repair skill",
            }
            return {"httpStatus": 200, "stop": "stop", "ms": 50, "usage": {"input": 250, "output": 120, "cacheRead": 0}, "output": json.dumps(p1)}

        if "arm2-r2-propose" in req_id:
            p2 = {
                "target_families": ["jwl_charge"],
                "upsert_functions": {"solve_jwl_charge": MOCK_AGENT_SYNTHESIZED_SKILLS["solve_jwl_charge"]},
                "upsert_playbook": {},
                "preflight_code": "",
                "predicted_delta": 0.2,
                "rationale": "Synthesize jwl_charge skill",
            }
            return {"httpStatus": 200, "stop": "stop", "ms": 50, "usage": {"input": 250, "output": 120, "cacheRead": 0}, "output": json.dumps(p2)}

        if "arm2-r3-propose" in req_id:
            p3_bad = {
                "target_families": ["probe_impulse"],
                "upsert_functions": {
                    "solve_probe_bad": {
                        "family": "probe_impulse",
                        "signature": "solve_probe_bad(samples)",
                        "description": "Naive constant guess",
                        "code": "def solve_probe_bad(samples):\n  return {'cleaned_count': 1, 't_arrival_s': 0.0, 'p_overpressure_peak_pa': 10.0, 'positive_phase_impulse_pa_s': 1.0}\n",
                    }
                },
                "upsert_playbook": {},
                "preflight_code": "",
                "predicted_delta": 0.2,
                "rationale": "Naive constant probe impulse approximation",
            }
            return {"httpStatus": 200, "stop": "stop", "ms": 45, "usage": {"input": 260, "output": 90, "cacheRead": 0}, "output": json.dumps(p3_bad)}

        if "arm2-r4-propose" in req_id:
            p4 = {
                "target_families": ["mesh_cfl_2d"],
                "upsert_functions": {"solve_mesh_cfl": MOCK_AGENT_SYNTHESIZED_SKILLS["solve_mesh_cfl"]},
                "upsert_playbook": {},
                "preflight_code": "",
                "predicted_delta": 0.2,
                "rationale": "Synthesize 2D shock CFL mesh sizer",
            }
            return {"httpStatus": 200, "stop": "stop", "ms": 50, "usage": {"input": 280, "output": 110, "cacheRead": 0}, "output": json.dumps(p4)}

        if "arm2-r5-propose" in req_id:
            p5 = {
                "target_families": ["routing_preflight"],
                "upsert_functions": {"solve_routing": MOCK_AGENT_SYNTHESIZED_SKILLS["solve_routing"]},
                "upsert_playbook": {"routing_preflight": ["Enforce 512 MiB host RAM reserve and int timeStep interval."]},
                "preflight_code": "",
                "predicted_delta": 0.2,
                "rationale": "Add 7-rule simulation_cli routing skill",
            }
            return {"httpStatus": 200, "stop": "stop", "ms": 50, "usage": {"input": 300, "output": 130, "cacheRead": 0}, "output": json.dumps(p5)}

        if "arm2-r6-propose" in req_id:
            assert "Naive constant probe impulse approximation" in usr_text
            p6 = {
                "target_families": ["probe_impulse"],
                "upsert_functions": {"solve_probe_impulse": MOCK_AGENT_SYNTHESIZED_SKILLS["solve_probe_impulse"]},
                "upsert_playbook": {"probe_impulse": ["Sort timestamps and interpolate first zero crossing."]},
                "preflight_code": (
                    "def check_draft(family, draft, inputs):\n"
                    "  issues = []\n"
                    "  if family == 'dict_repair' and draft.get('adjustTimeStep') is not True:\n"
                    "    issues.append('adjustTimeStep must be boolean true')\n"
                    "  return issues\n"
                ),
                "predicted_delta": 0.2,
                "rationale": "Exact zero-crossing probe integrator and check_draft preflight",
            }
            return {"httpStatus": 200, "stop": "stop", "ms": 55, "usage": {"input": 310, "output": 160, "cacheRead": 0}, "output": json.dumps(p6)}

        # Task execution turns (`-t1`, `-t2`, `-t3`)
        matched_tid = next((tid for tid in tasks_by_id if tid in req_id), None)
        assert matched_tid is not None, f"Unmatched task tag: {req_id}"
        task = tasks_by_id[matched_tid]

        if req_id.endswith("-t2"):
            # Extract deterministic sandbox output from followup user prompt and return its `result`
            marker = "returned:\n"
            idx = usr_text.index(marker) + len(marker)
            sb_json_line = usr_text[idx:].splitlines()[0]
            sb_payload = json.loads(sb_json_line)
            return {
                "httpStatus": 200,
                "stop": "stop",
                "ms": 25,
                "usage": {"input": 150, "output": 45, "cacheRead": 0},
                "output": json.dumps(sb_payload.get("result", {"wrong": True})),
            }

        # Turn 1: If the matching skill function is present in `sys_text`, invoke it via `tool_call`!
        fam_to_tool = {
            "dict_repair": "solve_dict_repair",
            "jwl_charge": "solve_jwl_charge",
            "probe_impulse": "solve_probe_impulse",
            "mesh_cfl_2d": "solve_mesh_cfl",
            "routing_preflight": "solve_routing",
        }
        desired_fn = fam_to_tool[task.family]
        if f"- {desired_fn} [" in sys_text:
            return {
                "httpStatus": 200,
                "stop": "stop",
                "ms": 20,
                "usage": {"input": 140, "output": 20, "cacheRead": 0},
                "output": json.dumps({"tool_call": {"name": desired_fn, "arguments": {}}}),
            }
        if task.family == "probe_impulse" and "- solve_probe_bad [" in sys_text:
            return {
                "httpStatus": 200,
                "stop": "stop",
                "ms": 20,
                "usage": {"input": 140, "output": 20, "cacheRead": 0},
                "output": json.dumps({"tool_call": {"name": "solve_probe_bad", "arguments": {}}}),
            }

        # Zero-tool baseline guess fails complex numerical/coupled constraints
        return {
            "httpStatus": 200,
            "stop": "stop",
            "ms": 20,
            "usage": {"input": 120, "output": 25, "cacheRead": 0},
            "output": json.dumps({"unverified_guess": True}),
        }

    run_dir = tmp_path / "mock_study"
    summary = run_autonomous_3arm_study(run_dir=run_dir, ask_fn=mock_llm, backoff_seconds=(0.0, 0.0))

    assert summary["budgets"]["total_logical_calls_used"] <= GLOBAL_HARD_CAP
    assert summary["budgets"]["arm1_oneshot_dev_calls_used"] <= DEV_BUDGET_PER_ARM
    assert summary["budgets"]["arm2_rsi_dev_calls_used"] <= DEV_BUDGET_PER_ARM
    assert summary["ledger_isolation"]["recovered_after_retry"] == 1

    arm0 = summary["arms"]["Arm0_frozen_baseline"]
    arm1 = summary["arms"]["Arm1_equal_budget_oneshot"]
    arm2 = summary["arms"]["Arm2_recursive_ast_rsi"]

    assert arm0["test_score"] == 0.0
    assert arm1["test_score"] == 0.4  # Solved 2/5 families in one-shot without sequential accumulation
    assert arm2["test_score"] == 1.0  # Solved all 5/5 families via 6-round single-family recursive accumulation + SIM!

    # Check Stage-1 early-stop rejection in Arm-2 Round 3 saved non-target calls
    r3_info = arm2["rounds"][2]
    assert r3_info["accepted"] is False
    assert r3_info["stage_stopped"] == "stage1_target_slice"
    assert len(arm2["lineage"]) == 6  # E_0 -> E_1 -> E_2 -> E_4 -> E_5 -> E_6
    assert arm2["has_preflight_code"] is True
    assert len(list((run_dir / "candidates").glob("g-*.json"))) >= 6

    # Verify dry plan matches frozen audit SHA
    plan = build_frozen_plan(run_dir)
    assert plan["audit_sha256"] == compute_autonomous_vaudit_sha256()
