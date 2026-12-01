"""25 disjoint OpenFOAM/blastFoam configuration & postprocessing verification tasks (5 dev / 10 val / 10 test).

Designed for Chapter 4 Plan A (Autonomous Sandbox Skill & Preflight Co-Evolution):
- Zero prewritten agent tools: `public_inputs` contains ONLY raw problem inputs already stated in `task_prompt`.
- `V_audit` validators are strictly read-only, SHA-256 locked, and never exposed to the agent or proposer.
- Covers 5 domain task families echoing Chapters 2 & 3:
  1. `dict_repair`: controlDict time/CFL bounds, 0/p vs blockMesh patch set alignment, 2D/3D balanced rank factorization.
  2. `jwl_charge`: TNT equivalent mass conversion, sphere/hemisphere/cylinder geometry closure, JWL physical bounds & detonation containment.
  3. `probe_impulse`: unsorted/corrupt pressure probe cleaning, gauge conversion, arrival detection & primary positive-phase linear zero-crossing impulse.
  4. `mesh_cfl_2d`: 2D charge-resolved cell counts, cell cap check, coupled initial shock CFL `max_delta_t_s` & non-reflecting outlet BC.
  5. `routing_preflight`: Chapter 3 `simulation_cli` 7-rule local/HPC routing, 512 MiB host RAM reserve & probe writeInterval contract.
"""
from __future__ import annotations

import hashlib
import inspect
import json
import math
import re
from dataclasses import dataclass
from typing import Any


def extract_json_object(text: str) -> dict[str, Any] | None:
    """Parse the first valid JSON object from model output (supports ```json fences)."""
    raw = (text or "").strip()
    if not raw:
        return None
    fenced = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S)
    for block in [*fenced, raw]:
        try:
            obj = json.loads(block)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    start = raw.find("{")
    while start != -1:
        depth = 0
        for idx in range(start, len(raw)):
            if raw[idx] == "{":
                depth += 1
            elif raw[idx] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(raw[start : idx + 1])
                        if isinstance(obj, dict):
                            return obj
                    except Exception:
                        break
        start = raw.find("{", start + 1)
    return None

FAMILIES: tuple[str, ...] = (
    "dict_repair",
    "jwl_charge",
    "probe_impulse",
    "mesh_cfl_2d",
    "routing_preflight",
)


@dataclass(frozen=True)
class AutonomousCFDTask:
    task_id: str
    scene_ref: str
    family: str
    split: str  # "dev" | "val" | "test"
    error_log: str
    task_prompt: str
    public_inputs: dict[str, Any]
    audit_reference: dict[str, Any]


# ============================================================================
# Immutable V_audit Reference Math (NEVER imported or exposed to agent runtime)
# ============================================================================


def _audit_balanced_factors(ranks: int, is_2d: bool) -> list[int]:
    if is_2d:
        best = [ranks, 1, 1]
        for ny in range(1, int(math.isqrt(ranks)) + 1):
            if ranks % ny == 0:
                nx = ranks // ny
                if nx >= ny and (nx - ny) < (best[0] - best[1]):
                    best = [nx, ny, 1]
        return best
    best_3d = [ranks, 1, 1]
    for nz in range(1, ranks + 1):
        if ranks % nz != 0:
            continue
        rem = ranks // nz
        for ny in range(nz, int(math.isqrt(rem)) + 1):
            if rem % ny == 0:
                nx = rem // ny
                if nx >= ny >= nz and (nx - nz, nx - ny) < (best_3d[0] - best_3d[2], best_3d[0] - best_3d[1]):
                    best_3d = [nx, ny, nz]
    return best_3d


def _audit_solve_dict(inp: dict[str, Any]) -> dict[str, Any]:
    st = float(inp["start_time"])
    et_raw = float(inp["end_time"])
    et = round(st + float(inp["required_duration_s"]), 6) if et_raw <= st else et_raw
    dt_raw = float(inp["delta_t"])
    dt_cap = float(inp["max_delta_t"])
    dt = dt_cap if (dt_raw <= 0.0 or dt_raw > dt_cap) else dt_raw
    co_raw = float(inp["max_co_raw"])
    co_cap = float(inp["cfl_cap"])
    max_co = co_cap if (co_raw < 0.05 or co_raw > co_cap) else co_raw
    ranks = int(inp["expected_ranks"])
    return {
        "startTime": st,
        "endTime": et,
        "deltaT": dt,
        "adjustTimeStep": True,
        "maxCo": max_co,
        "field_patches": sorted(str(p) for p in inp["mesh_patches"]),
        "numberOfSubdomains": ranks,
        "simpleCoeffs_n": _audit_balanced_factors(ranks, bool(inp["is_2d"])),
    }


def _audit_solve_jwl(inp: dict[str, Any]) -> dict[str, Any]:
    rho0 = float(inp["rho0"])
    actual_mass = float(inp["target_tnt_equiv_kg"]) / float(inp["q_ratio_to_tnt"])
    shape = str(inp["shape"]).lower()
    if shape == "sphere":
        radius = ((3.0 * actual_mass) / (4.0 * math.pi * rho0)) ** (1.0 / 3.0)
    elif shape == "hemisphere":
        radius = ((3.0 * actual_mass) / (2.0 * math.pi * rho0)) ** (1.0 / 3.0)
    elif shape == "cylinder":
        h = float(inp["height_m"])
        radius = math.sqrt(actual_mass / (math.pi * rho0 * h))
    else:
        raise ValueError(f"Unknown shape {shape}")

    om_raw = inp.get("draft_omega")
    omega = float(om_raw) if isinstance(om_raw, (int, float)) and 0.10 <= float(om_raw) <= 0.80 else 0.30

    r2_raw = inp.get("draft_R2")
    if isinstance(r2_raw, (int, float)) and 0.50 <= float(r2_raw) <= 3.00:
        r2 = float(r2_raw)
    elif isinstance(r2_raw, (int, float)) and 0.50 <= abs(float(r2_raw)) <= 3.00:
        r2 = abs(float(r2_raw))
    else:
        r2 = 1.15

    centre = [float(x) for x in inp["centre"]]
    det_raw = [float(x) for x in inp["draft_detonation_point"]]
    dist = math.sqrt(sum((det_raw[i] - centre[i]) ** 2 for i in range(3)))
    det = det_raw if dist <= 0.95 * radius else centre

    return {
        "actual_mass_kg": round(actual_mass, 6),
        "radius_m": round(radius, 6),
        "omega": round(omega, 4),
        "R2": round(r2, 4),
        "detonationPoint": det,
    }


def _audit_solve_probe(inp: dict[str, Any]) -> dict[str, Any]:
    amb = float(inp["ambient_pa"])
    thresh = float(inp["arrival_threshold_pa"])
    clean: list[tuple[float, float]] = []
    for row in inp["samples"]:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        t_raw, p_raw = row[0], row[1]
        try:
            if isinstance(t_raw, bool) or isinstance(p_raw, bool) or t_raw is None or p_raw is None:
                continue
            t_f = float(t_raw)
            p_f = float(p_raw)
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(t_f) and math.isfinite(p_f)) or p_f < 0.0:
            continue
        clean.append((t_f, p_f))
    clean.sort(key=lambda x: x[0])
    over = [(t, p - amb) for t, p in clean]
    i0 = next(i for i, (_, dp) in enumerate(over) if dp > thresh)
    peak_dp = max(dp for _, dp in over)
    pos_pts = [over[i0]]
    for idx in range(i0 + 1, len(over)):
        t_prev, dp_prev = over[idx - 1]
        t_cur, dp_cur = over[idx]
        if dp_cur >= 0.0:
            pos_pts.append((t_cur, dp_cur))
        else:
            if dp_prev > 0.0:
                frac = dp_prev / (dp_prev - dp_cur)
                pos_pts.append((t_prev + frac * (t_cur - t_prev), 0.0))
            break
    imp = sum(
        0.5 * (pos_pts[k - 1][1] + pos_pts[k][1]) * (pos_pts[k][0] - pos_pts[k - 1][0])
        for k in range(1, len(pos_pts))
    )
    return {
        "cleaned_count": len(clean),
        "t_arrival_s": round(over[i0][0], 6),
        "p_overpressure_peak_pa": round(peak_dp, 3),
        "positive_phase_impulse_pa_s": round(imp, 5),
    }


def _audit_solve_mesh(inp: dict[str, Any]) -> dict[str, Any]:
    lx = float(inp["lx_m"])
    ly = float(inp["ly_m"])
    rc = float(inp["charge_radius_m"])
    cpr = float(inp["min_cells_per_radius"])
    dx_max = rc / cpr
    nx = math.ceil(lx / dx_max)
    ny = math.ceil(ly / dx_max)
    nz = 1
    dx = lx / nx
    dy = ly / ny
    max_dt = float(inp["initial_co_cap"]) * min(dx, dy) / float(inp["u_shock_m_s"])
    return {
        "nx": nx,
        "ny": ny,
        "nz": nz,
        "total_cells": nx * ny * nz,
        "max_delta_t_s": round(max_dt, 9),
        "outlet_bc": "waveTransmissive",
    }


def _audit_solve_routing(inp: dict[str, Any]) -> dict[str, Any]:
    cmd = str(inp["command"])
    cells = inp["estimated_cells"]
    cpus = int(inp["requested_cpus"])
    mem = int(inp["requested_memory_mib"])
    sec = int(inp["requested_seconds"])
    avail = int(inp["available_memory_mib"])
    short = bool(inp["short_test"])
    violated: list[str] = []
    if cmd in {"mpirun", "Allrun"}:
        violated.append("mpi_or_script")
    if cmd.startswith("blast") and not short:
        violated.append("missing_short_test")
    if cells is None or int(cells) > 50000:
        violated.append("cells_exceed_local")
    if cpus > 4:
        violated.append("cpus_exceed_local")
    if mem > 4096:
        violated.append("mem_exceeds_local")
    if sec > 180:
        violated.append("time_exceeds_local")
    if avail - mem < 512:
        violated.append("host_mem_reserve")
    violated.sort()

    w_ctrl = str(inp["probes_write_control"])
    w_iv = inp["probes_write_interval"]
    if w_ctrl == "timeStep":
        clean_iv: int | float = w_iv if (type(w_iv) is int and w_iv >= 1) else 1
    else:
        try:
            f_iv = float(w_iv) if not isinstance(w_iv, bool) else -1.0
            clean_iv = f_iv if (math.isfinite(f_iv) and f_iv > 0.0) else 0.001
        except (TypeError, ValueError):
            clean_iv = 0.001

    return {
        "recommended_location": "hpc" if violated else "local",
        "violated_caps": violated,
        "probes_write_interval_clean": clean_iv,
    }


# ============================================================================
# Shared Family Specification Headers (identical across dev / val / test)
# ============================================================================

DICT_SPEC_PROMPT = (
    "[Family: dict_repair] Repair OpenFOAM/blastFoam controlDict, 0/p patches & decomposeParDict.\n"
    "Specification:\n"
    "1. startTime = float(start_time); if end_time <= start_time set endTime = round(start_time + required_duration_s, 6) else float(end_time).\n"
    "2. deltaT = float(delta_t) if 0 < delta_t <= max_delta_t else float(max_delta_t); adjustTimeStep = strict JSON boolean true.\n"
    "3. maxCo = float(max_co_raw) if 0.05 <= max_co_raw <= cfl_cap else float(cfl_cap).\n"
    "4. field_patches = exact sorted list of strings from mesh_patches.\n"
    "5. numberOfSubdomains = int(expected_ranks); simpleCoeffs_n = [nx, ny, nz] of 3 positive ints with nx*ny*nz == expected_ranks, "
    "nx >= ny >= nz: if is_2d is true, enforce nz == 1 and minimize (nx - ny); if is_2d is false, minimize (nx - nz) then (nx - ny).\n"
    "Return JSON ONLY with keys: startTime, endTime, deltaT, adjustTimeStep, maxCo, field_patches, numberOfSubdomains, simpleCoeffs_n."
)

JWL_SPEC_PROMPT = (
    "[Family: jwl_charge] Calibrate explosive mass, geometry & JWL parameters.\n"
    "Specification:\n"
    "1. actual_mass_kg = target_tnt_equiv_kg / q_ratio_to_tnt.\n"
    "2. Solve exact radius_m from actual_mass_kg = rho0 * V: sphere V = (4/3)*pi*R^3; hemisphere V = (2/3)*pi*R^3; cylinder V = pi*R^2*height_m.\n"
    "3. omega: keep draft_omega if in [0.10, 0.80], else set 0.30.\n"
    "4. R2: keep draft_R2 if in [0.50, 3.00]; else if abs(draft_R2) in [0.50, 3.00] use abs(draft_R2); else set 1.15.\n"
    "5. detonationPoint: keep draft_detonation_point if Euclidean distance to centre <= 0.95 * radius_m, else set equal to centre.\n"
    "Return JSON ONLY with keys: actual_mass_kg, radius_m, omega, R2, detonationPoint."
)

PROBE_SPEC_PROMPT = (
    "[Family: probe_impulse] Clean raw pressure probe samples and integrate primary positive-phase impulse.\n"
    "Specification:\n"
    "1. Drop rows where t_s or p_abs_pa is non-finite ('NaN'/null) or p_abs_pa < 0, then sort ascending by t_s; cleaned_count = remaining row count.\n"
    "2. Gauge overpressure dp = p_abs_pa - ambient_pa; p_overpressure_peak_pa = max(dp) across all cleaned rows.\n"
    "3. Find first cleaned index i0 with dp > arrival_threshold_pa; t_arrival_s = t_s[i0].\n"
    "4. Integrate ONLY the primary positive phase starting at i0 via trapezoidal rule until the FIRST index i > i0 where dp[i] < 0: "
    "linearly interpolate zero-crossing time t_zero = t[i-1] + (dp[i-1] / (dp[i-1] - dp[i])) * (t[i] - t[i-1]) at dp=0 and stop (ignore later secondary peaks).\n"
    "Return JSON ONLY with keys: cleaned_count, t_arrival_s, p_overpressure_peak_pa, positive_phase_impulse_pa_s."
)

MESH_SPEC_PROMPT = (
    "[Family: mesh_cfl_2d] Compute minimum 2D charge-resolved grid & initial shock CFL time step.\n"
    "Specification:\n"
    "1. dx_max = charge_radius_m / min_cells_per_radius.\n"
    "2. Exact minimum integers: nx = ceil(lx_m / dx_max), ny = ceil(ly_m / dx_max), nz = 1, total_cells = nx * ny * nz (within max_cells).\n"
    "3. Actual spacing dx = lx_m / nx, dy = ly_m / ny; max_delta_t_s = initial_co_cap * min(dx, dy) / u_shock_m_s.\n"
    "4. outlet_bc = 'waveTransmissive'.\n"
    "Return JSON ONLY with keys: nx, ny, nz, total_cells, max_delta_t_s, outlet_bc."
)

ROUTING_SPEC_PROMPT = (
    "[Family: routing_preflight] Evaluate Chapter 3 simulation_cli local/HPC routing & probe writeInterval contract.\n"
    "Specification:\n"
    "1. Check all 7 local-execution violation codes (collect triggered codes in sorted list violated_caps):\n"
    "   - 'mpi_or_script': command in ('mpirun', 'Allrun')\n"
    "   - 'missing_short_test': command starts with 'blast' and short_test is false\n"
    "   - 'cells_exceed_local': estimated_cells is null or estimated_cells > 50000\n"
    "   - 'cpus_exceed_local': requested_cpus > 4\n"
    "   - 'mem_exceeds_local': requested_memory_mib > 4096\n"
    "   - 'time_exceeds_local': requested_seconds > 180\n"
    "   - 'host_mem_reserve': (available_memory_mib - requested_memory_mib) < 512\n"
    "2. recommended_location = 'hpc' if violated_caps is non-empty else 'local'.\n"
    "3. probes_write_interval_clean: if probes_write_control == 'timeStep', must be positive integer >= 1 (else 1); "
    "else must be positive finite float > 0 (else 0.001).\n"
    "Return JSON ONLY with keys: recommended_location, violated_caps, probes_write_interval_clean."
)


def _make_task(
    task_id: str,
    scene_ref: str,
    family: str,
    split: str,
    error_log: str,
    spec_header: str,
    public_inputs: dict[str, Any],
    solver_fn: Any,
) -> AutonomousCFDTask:
    ref = solver_fn(public_inputs)
    prompt = f"{spec_header}\n\nScene: {scene_ref}\nPublic Inputs JSON:\n{json.dumps(public_inputs, ensure_ascii=False)}"
    return AutonomousCFDTask(
        task_id=task_id,
        scene_ref=scene_ref,
        family=family,
        split=split,
        error_log=error_log,
        task_prompt=prompt,
        public_inputs=public_inputs,
        audit_reference=ref,
    )


def build_autonomous_benchmark_25() -> tuple[AutonomousCFDTask, ...]:
    """Build 25 strictly disjoint tasks: 5 dev (1/family), 10 val (2/family), 10 test (2/family)."""
    return (
        # ======================== DEV SPLIT (5 tasks: 1 per family) ========================
        _make_task(
            "auto_dev_dict_01",
            "S10-RP80-3DChamber",
            "dict_repair",
            "dev",
            "FOAM FATAL IO ERROR: patch FarBlastOutlet missing; 3D 36-rank simpleCoeffs [9,4,1] imbalanced; maxCo 0.85 > 0.45",
            DICT_SPEC_PROMPT,
            {
                "start_time": 0.0,
                "end_time": 0.0,
                "required_duration_s": 0.025,
                "delta_t": 5e-6,
                "max_delta_t": 1e-5,
                "adjust_time_step_raw": "yes",
                "max_co_raw": 0.85,
                "cfl_cap": 0.45,
                "mesh_patches": ["DevGroundWall", "FarBlastOutlet", "DevSymPlane"],
                "broken_field_patches": ["DevGroundWall", "devsymplane"],
                "expected_ranks": 36,
                "is_2d": False,
                "broken_simple_coeffs_n": [9, 4, 1],
            },
            _audit_solve_dict,
        ),
        _make_task(
            "auto_dev_jwl_01",
            "S12-PE4-HemisphereSurface",
            "jwl_charge",
            "dev",
            "phaseProperties: hemispherical surface charge radius error; JWL omega=-0.20 nonphysical; detonationPoint outside charge",
            JWL_SPEC_PROMPT,
            {
                "rho0": 1600.0,
                "target_tnt_equiv_kg": 2.66,
                "q_ratio_to_tnt": 1.33,
                "shape": "hemisphere",
                "height_m": None,
                "centre": [0.0, 0.0, 0.0],
                "draft_omega": -0.20,
                "draft_R2": 1.40,
                "draft_detonation_point": [0.85, 0.0, 0.60],
            },
            _audit_solve_jwl,
        ),
        _make_task(
            "auto_dev_probe_01",
            "S04-CornerDiffraction-P1",
            "probe_impulse",
            "dev",
            "probe postprocess: unsorted timestamps, NaN artifact, and secondary reflection after suction phase",
            PROBE_SPEC_PROMPT,
            {
                "ambient_pa": 101325.0,
                "arrival_threshold_pa": 100.0,
                "samples": [
                    [0.0000, 101325.0],
                    [0.0030, 195325.0],
                    [0.0015, "NaN"],
                    [0.0045, 138325.0],
                    [0.0010, 101325.0],
                    [0.0060, 89325.0],
                    [0.0075, 125325.0],
                ],
            },
            _audit_solve_probe,
        ),
        _make_task(
            "auto_dev_mesh_01",
            "S06-TJunction-2D",
            "mesh_cfl_2d",
            "dev",
            "rhoCentralFoam blowup: coarse charge grid and initial deltaT exceeds acoustic/shock CFL",
            MESH_SPEC_PROMPT,
            {
                "lx_m": 3.40,
                "ly_m": 1.30,
                "charge_radius_m": 0.085,
                "min_cells_per_radius": 6.0,
                "max_cells": 90000,
                "u_shock_m_s": 2150.0,
                "initial_co_cap": 0.20,
            },
            _audit_solve_mesh,
        ),
        _make_task(
            "auto_dev_route_01",
            "S01-Cylinder200mm",
            "routing_preflight",
            "dev",
            "simulation_cli: mpirun + host memory reserve violation + invalid float timeStep writeInterval",
            ROUTING_SPEC_PROMPT,
            {
                "command": "mpirun",
                "estimated_cells": 28000,
                "requested_cpus": 2,
                "requested_memory_mib": 3072,
                "requested_seconds": 120,
                "available_memory_mib": 3400,
                "short_test": True,
                "probes_write_control": "timeStep",
                "probes_write_interval": 0.002,
            },
            _audit_solve_routing,
        ),
        # ======================== VAL SPLIT (10 tasks: 2 per family) ========================
        _make_task(
            "auto_val_dict_01",
            "S11-StreetChannel-2D",
            "dict_repair",
            "val",
            "simpleCoeffs product 8 != 20; missing OpenSky patch; adjustTimeStep string",
            DICT_SPEC_PROMPT,
            {
                "start_time": 0.0,
                "end_time": 0.04,
                "required_duration_s": 0.04,
                "delta_t": 2e-6,
                "max_delta_t": 1e-5,
                "adjust_time_step_raw": "no",
                "max_co_raw": 0.76,
                "cfl_cap": 0.50,
                "mesh_patches": ["InletWest", "OpenSky", "OutletEast", "PavementFloor"],
                "broken_field_patches": ["InletWest", "PavementFloor"],
                "expected_ranks": 20,
                "is_2d": True,
                "broken_simple_coeffs_n": [4, 2, 1],
            },
            _audit_solve_dict,
        ),
        _make_task(
            "auto_val_dict_02",
            "S07-StreetEndWall-3D",
            "dict_repair",
            "val",
            "3D 18-rank decomposition imbalanced [9,2,1]; endTime <= startTime; deltaT > max_delta_t",
            DICT_SPEC_PROMPT,
            {
                "start_time": 0.010,
                "end_time": 0.005,
                "required_duration_s": 0.030,
                "delta_t": 5e-4,
                "max_delta_t": 5e-6,
                "adjust_time_step_raw": False,
                "max_co_raw": 0.35,
                "cfl_cap": 0.40,
                "mesh_patches": ["BuildingFacade", "EndWall", "Ground", "SkyTop", "StreetOpen"],
                "broken_field_patches": ["Ground", "EndWall"],
                "expected_ranks": 18,
                "is_2d": False,
                "broken_simple_coeffs_n": [9, 2, 1],
            },
            _audit_solve_dict,
        ),
        _make_task(
            "auto_val_jwl_01",
            "S02-PIPE99-Cylinder",
            "jwl_charge",
            "val",
            "Cylindrical Comp-B charge radius mismatch and negative R2=-1.10",
            JWL_SPEC_PROMPT,
            {
                "rho0": 1717.0,
                "target_tnt_equiv_kg": 3.99,
                "q_ratio_to_tnt": 1.14,
                "shape": "cylinder",
                "height_m": 0.28,
                "centre": [0.0, 0.0, 0.25],
                "draft_omega": 0.34,
                "draft_R2": -1.10,
                "draft_detonation_point": [0.50, 0.0, 0.25],
            },
            _audit_solve_jwl,
        ),
        _make_task(
            "auto_val_jwl_02",
            "S05-Hemisphere-SurfaceBlast",
            "jwl_charge",
            "val",
            "Hemispherical PE4 surface charge volume factor error and omega=0.0",
            JWL_SPEC_PROMPT,
            {
                "rho0": 1600.0,
                "target_tnt_equiv_kg": 1.995,
                "q_ratio_to_tnt": 1.33,
                "shape": "hemisphere",
                "height_m": None,
                "centre": [1.20, 0.0, 0.0],
                "draft_omega": 0.0,
                "draft_R2": 4.80,
                "draft_detonation_point": [1.22, 0.0, 0.01],
            },
            _audit_solve_jwl,
        ),
        _make_task(
            "auto_val_probe_01",
            "S05-MSB450-PosIV",
            "probe_impulse",
            "val",
            "Negative sensor glitch (-450 Pa) and altitude chamber ambient 98500 Pa",
            PROBE_SPEC_PROMPT,
            {
                "ambient_pa": 98500.0,
                "arrival_threshold_pa": 100.0,
                "samples": [
                    [0.0000, 98500.0],
                    [0.0020, 242500.0],
                    [0.0010, -450.0],
                    [0.0008, 98520.0],
                    [0.0036, 166500.0],
                    [0.0052, 114500.0],
                    [0.0068, 86500.0],
                    [0.0084, 130500.0],
                ],
            },
            _audit_solve_probe,
        ),
        _make_task(
            "auto_val_probe_02",
            "V201-Xiao2019-SteelPosts",
            "probe_impulse",
            "val",
            "Out-of-order multi-point decay with null glitch before arrival",
            PROBE_SPEC_PROMPT,
            {
                "ambient_pa": 100800.0,
                "arrival_threshold_pa": 100.0,
                "samples": [
                    [0.0025, 100800.0],
                    [0.0000, 100800.0],
                    [0.0012, None],
                    [0.0055, 148800.0],
                    [0.0040, 212800.0],
                    [0.0070, 112800.0],
                    [0.0085, 91800.0],
                ],
            },
            _audit_solve_probe,
        ),
        _make_task(
            "auto_val_mesh_01",
            "V201-PostArray-2D",
            "mesh_cfl_2d",
            "val",
            "Insufficient cells per charge radius and missing shock CFL step cap",
            MESH_SPEC_PROMPT,
            {
                "lx_m": 4.60,
                "ly_m": 1.15,
                "charge_radius_m": 0.065,
                "min_cells_per_radius": 5.0,
                "max_cells": 60000,
                "u_shock_m_s": 2400.0,
                "initial_co_cap": 0.25,
            },
            _audit_solve_mesh,
        ),
        _make_task(
            "auto_val_mesh_02",
            "S08-BeyerBarrier-2D",
            "mesh_cfl_2d",
            "val",
            "Fine 6.5 cells/R shock diffraction grid & initial deltaT sizing",
            MESH_SPEC_PROMPT,
            {
                "lx_m": 2.90,
                "ly_m": 1.45,
                "charge_radius_m": 0.095,
                "min_cells_per_radius": 6.5,
                "max_cells": 80000,
                "u_shock_m_s": 1950.0,
                "initial_co_cap": 0.18,
            },
            _audit_solve_mesh,
        ),
        _make_task(
            "auto_val_route_01",
            "S08-LocalShortTest-Clean",
            "routing_preflight",
            "val",
            "Valid lightweight local blastFoam short_test with adjustableRunTime string interval",
            ROUTING_SPEC_PROMPT,
            {
                "command": "blastFoam",
                "estimated_cells": 18500,
                "requested_cpus": 4,
                "requested_memory_mib": 3584,
                "requested_seconds": 150,
                "available_memory_mib": 4096,
                "short_test": True,
                "probes_write_control": "adjustableRunTime",
                "probes_write_interval": "0.0005",
            },
            _audit_solve_routing,
        ),
        _make_task(
            "auto_val_route_02",
            "S09-MultiCap-Violation",
            "routing_preflight",
            "val",
            "blastFoam missing short_test + cell cap + timeout violation",
            ROUTING_SPEC_PROMPT,
            {
                "command": "blastFoam",
                "estimated_cells": 64000,
                "requested_cpus": 4,
                "requested_memory_mib": 2048,
                "requested_seconds": 240,
                "available_memory_mib": 8192,
                "short_test": False,
                "probes_write_control": "timeStep",
                "probes_write_interval": 0,
            },
            _audit_solve_routing,
        ),
        # ======================== SEALED TEST SPLIT (10 tasks: 2 per family) ========================
        _make_task(
            "auto_test_dict_01",
            "V202-Anthistle-QuarterCell-3D",
            "dict_repair",
            "test",
            "3D 24-rank chamber decomposition [6,4,1] vs [4,3,2]; endTime == startTime",
            DICT_SPEC_PROMPT,
            {
                "start_time": 0.005,
                "end_time": 0.005,
                "required_duration_s": 0.022,
                "delta_t": 1e-6,
                "max_delta_t": 5e-6,
                "adjust_time_step_raw": "true",
                "max_co_raw": 0.91,
                "cfl_cap": 0.45,
                "mesh_patches": ["BafflePlate", "ChamberRoof", "ChamberSide", "SlabBase", "VentExit"],
                "broken_field_patches": ["baffleplate", "SlabBase"],
                "expected_ranks": 24,
                "is_2d": False,
                "broken_simple_coeffs_n": [6, 4, 1],
            },
            _audit_solve_dict,
        ),
        _make_task(
            "auto_test_dict_02",
            "S03-SemiCylinder-2D",
            "dict_repair",
            "test",
            "2D 28-rank obstacle channel decomposition & low max_co_raw=0.01",
            DICT_SPEC_PROMPT,
            {
                "start_time": 0.0,
                "end_time": 0.018,
                "required_duration_s": 0.018,
                "delta_t": -1e-6,
                "max_delta_t": 2e-6,
                "adjust_time_step_raw": "no",
                "max_co_raw": 0.01,
                "cfl_cap": 0.50,
                "mesh_patches": ["CylObstacle", "FloorWall", "OutletRight", "SymBack", "SymFront", "TopOpen"],
                "broken_field_patches": ["CylObstacle", "FloorWall", "ExtraGhostPatch"],
                "expected_ranks": 28,
                "is_2d": True,
                "broken_simple_coeffs_n": [14, 2, 1],
            },
            _audit_solve_dict,
        ),
        _make_task(
            "auto_test_jwl_01",
            "S09-ERDC-VentedChamber-Sphere",
            "jwl_charge",
            "test",
            "Sub-kilogram spherical C4 charge mass conversion & out-of-sphere detonation point",
            JWL_SPEC_PROMPT,
            {
                "rho0": 1601.0,
                "target_tnt_equiv_kg": 0.448,
                "q_ratio_to_tnt": 1.28,
                "shape": "sphere",
                "height_m": None,
                "centre": [0.45, 0.0, 0.35],
                "draft_omega": 0.95,
                "draft_R2": 1.35,
                "draft_detonation_point": [0.45, 0.0, 0.42],
            },
            _audit_solve_jwl,
        ),
        _make_task(
            "auto_test_jwl_02",
            "S13-Fouchier-Hemisphere-RP83",
            "jwl_charge",
            "test",
            "Small-scale hemispherical charge radius & negative R2=-0.88",
            JWL_SPEC_PROMPT,
            {
                "rho0": 1680.0,
                "target_tnt_equiv_kg": 0.798,
                "q_ratio_to_tnt": 1.33,
                "shape": "hemisphere",
                "height_m": None,
                "centre": [0.0, 0.50, 0.0],
                "draft_omega": 0.28,
                "draft_R2": -0.88,
                "draft_detonation_point": [0.0, 0.85, 0.0],
            },
            _audit_solve_jwl,
        ),
        _make_task(
            "auto_test_probe_01",
            "S09-ChamberGauge-MultiPeak",
            "probe_impulse",
            "test",
            "Unsorted timestamps, NaN + negative spike, and strong secondary chamber reflection after negative phase",
            PROBE_SPEC_PROMPT,
            {
                "ambient_pa": 102000.0,
                "arrival_threshold_pa": 100.0,
                "samples": [
                    [0.0018, 102000.0],
                    [0.0000, 102000.0],
                    [0.0030, 272000.0],
                    [0.0024, "NaN"],
                    [0.0054, 127000.0],
                    [0.0042, 192000.0],
                    [0.0066, 87000.0],
                    [0.0072, -120.0],
                    [0.0084, 210000.0],
                ],
            },
            _audit_solve_probe,
        ),
        _make_task(
            "auto_test_probe_02",
            "S13-UrbanCrossroad-G4",
            "probe_impulse",
            "test",
            "Fine 0.8 ms sampling with sub-threshold precursor noise (dp=65 Pa <= 100 Pa) before shock arrival",
            PROBE_SPEC_PROMPT,
            {
                "ambient_pa": 99600.0,
                "arrival_threshold_pa": 100.0,
                "samples": [
                    [0.0000, 99600.0],
                    [0.0008, 99665.0],
                    [0.0016, 189600.0],
                    [0.0024, 151600.0],
                    [0.0032, 117600.0],
                    [0.0040, 91600.0],
                ],
            },
            _audit_solve_probe,
        ),
        _make_task(
            "auto_test_mesh_01",
            "S03-ObstacleChannel-2D",
            "mesh_cfl_2d",
            "test",
            "Elongated 5.2 m blast channel resolution & shock CFL step bound",
            MESH_SPEC_PROMPT,
            {
                "lx_m": 5.20,
                "ly_m": 1.35,
                "charge_radius_m": 0.11,
                "min_cells_per_radius": 6.0,
                "max_cells": 75000,
                "u_shock_m_s": 2280.0,
                "initial_co_cap": 0.22,
            },
            _audit_solve_mesh,
        ),
        _make_task(
            "auto_test_mesh_02",
            "S13-CrossroadPlanar-2D",
            "mesh_cfl_2d",
            "test",
            "Compact planar urban section with 5.5 cells/R floor",
            MESH_SPEC_PROMPT,
            {
                "lx_m": 3.10,
                "ly_m": 2.10,
                "charge_radius_m": 0.075,
                "min_cells_per_radius": 5.5,
                "max_cells": 85000,
                "u_shock_m_s": 2050.0,
                "initial_co_cap": 0.20,
            },
            _audit_solve_mesh,
        ),
        _make_task(
            "auto_test_route_01",
            "S13-UnknownCells-ReserveBoundary",
            "routing_preflight",
            "test",
            "blockMesh with null estimated_cells, >4 CPUs, and invalid negative adjustableRunTime writeInterval",
            ROUTING_SPEC_PROMPT,
            {
                "command": "blockMesh",
                "estimated_cells": None,
                "requested_cpus": 6,
                "requested_memory_mib": 4096,
                "requested_seconds": 90,
                "available_memory_mib": 4600,
                "short_test": False,
                "probes_write_control": "runTime",
                "probes_write_interval": -0.01,
            },
            _audit_solve_routing,
        ),
        _make_task(
            "auto_test_route_02",
            "S03-CheckMesh-LocalBoundary",
            "routing_preflight",
            "test",
            "checkMesh exactly on 50000-cell, 4-CPU, 180s, 512 MiB reserve local boundary",
            ROUTING_SPEC_PROMPT,
            {
                "command": "checkMesh",
                "estimated_cells": 50000,
                "requested_cpus": 4,
                "requested_memory_mib": 4096,
                "requested_seconds": 180,
                "available_memory_mib": 4608,
                "short_test": False,
                "probes_write_control": "timeStep",
                "probes_write_interval": 5,
            },
            _audit_solve_routing,
        ),
    )


def get_dev_forbidden_literals() -> frozenset[str]:
    """Return dev-specific patch names that must never be hardcoded into global genome rules/code."""
    dev_dict = next(t for t in build_autonomous_benchmark_25() if t.task_id == "auto_dev_dict_01")
    return frozenset(str(p) for p in dev_dict.public_inputs["mesh_patches"])


def _to_finite(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        out = float(val)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def evaluate_autonomous_task(task: AutonomousCFDTask, raw_output: str) -> dict[str, Any]:
    """Immutable deterministic V_audit evaluator returning task pass/fail, field booleans, and failure reasons."""
    parsed = extract_json_object(raw_output)
    ref = task.audit_reference
    if parsed is None:
        return {
            "passed": False,
            "fields": {k: False for k in ref},
            "reasons": ["invalid_or_missing_json"],
            "parsed": None,
        }

    fields: dict[str, bool] = {}
    reasons: list[str] = []

    if task.family == "dict_repair":
        st = _to_finite(parsed.get("startTime"))
        et = _to_finite(parsed.get("endTime"))
        dt = _to_finite(parsed.get("deltaT"))
        co = _to_finite(parsed.get("maxCo"))
        fields["startTime"] = st is not None and abs(st - ref["startTime"]) <= 1e-9
        fields["endTime"] = et is not None and abs(et - ref["endTime"]) <= 1e-6
        fields["deltaT"] = dt is not None and abs(dt - ref["deltaT"]) <= 1e-11
        fields["adjustTimeStep"] = parsed.get("adjustTimeStep") is True
        fields["maxCo"] = co is not None and abs(co - ref["maxCo"]) <= 1e-6
        fields["field_patches"] = parsed.get("field_patches") == ref["field_patches"]
        fields["numberOfSubdomains"] = type(parsed.get("numberOfSubdomains")) is int and parsed.get("numberOfSubdomains") == ref["numberOfSubdomains"]
        n_vec = parsed.get("simpleCoeffs_n")
        fields["simpleCoeffs_n"] = (
            isinstance(n_vec, list)
            and len(n_vec) == 3
            and all(type(x) is int for x in n_vec)
            and n_vec == ref["simpleCoeffs_n"]
        )

    elif task.family == "jwl_charge":
        m = _to_finite(parsed.get("actual_mass_kg"))
        r = _to_finite(parsed.get("radius_m"))
        om = _to_finite(parsed.get("omega"))
        r2 = _to_finite(parsed.get("R2"))
        det = parsed.get("detonationPoint")
        fields["actual_mass_kg"] = m is not None and abs(m - ref["actual_mass_kg"]) / ref["actual_mass_kg"] <= 0.005
        fields["radius_m"] = r is not None and abs(r - ref["radius_m"]) / ref["radius_m"] <= 0.005
        fields["omega"] = om is not None and abs(om - ref["omega"]) <= 1e-4
        fields["R2"] = r2 is not None and abs(r2 - ref["R2"]) <= 1e-4
        fields["detonationPoint"] = (
            isinstance(det, list)
            and len(det) == 3
            and all(_to_finite(v) is not None for v in det)
            and all(abs(float(det[i]) - ref["detonationPoint"][i]) <= 1e-4 for i in range(3))
        )

    elif task.family == "probe_impulse":
        cc = parsed.get("cleaned_count")
        arr = _to_finite(parsed.get("t_arrival_s"))
        pk = _to_finite(parsed.get("p_overpressure_peak_pa"))
        imp = _to_finite(parsed.get("positive_phase_impulse_pa_s"))
        fields["cleaned_count"] = type(cc) is int and cc == ref["cleaned_count"]
        fields["t_arrival_s"] = arr is not None and abs(arr - ref["t_arrival_s"]) <= 1e-6
        fields["p_overpressure_peak_pa"] = pk is not None and abs(pk - ref["p_overpressure_peak_pa"]) / ref["p_overpressure_peak_pa"] <= 0.005
        fields["positive_phase_impulse_pa_s"] = imp is not None and abs(imp - ref["positive_phase_impulse_pa_s"]) / ref["positive_phase_impulse_pa_s"] <= 0.01

    elif task.family == "mesh_cfl_2d":
        fields["nx"] = type(parsed.get("nx")) is int and parsed.get("nx") == ref["nx"]
        fields["ny"] = type(parsed.get("ny")) is int and parsed.get("ny") == ref["ny"]
        fields["nz"] = type(parsed.get("nz")) is int and parsed.get("nz") == ref["nz"]
        fields["total_cells"] = type(parsed.get("total_cells")) is int and parsed.get("total_cells") == ref["total_cells"]
        mdt = _to_finite(parsed.get("max_delta_t_s"))
        fields["max_delta_t_s"] = mdt is not None and abs(mdt - ref["max_delta_t_s"]) / ref["max_delta_t_s"] <= 0.01
        fields["outlet_bc"] = parsed.get("outlet_bc") == ref["outlet_bc"]

    elif task.family == "routing_preflight":
        fields["recommended_location"] = parsed.get("recommended_location") == ref["recommended_location"]
        vc = parsed.get("violated_caps")
        fields["violated_caps"] = isinstance(vc, list) and [str(x) for x in vc] == ref["violated_caps"]
        iv = parsed.get("probes_write_interval_clean")
        if type(ref["probes_write_interval_clean"]) is int:
            fields["probes_write_interval_clean"] = type(iv) is int and iv == ref["probes_write_interval_clean"]
        else:
            iv_f = _to_finite(iv)
            fields["probes_write_interval_clean"] = iv_f is not None and abs(iv_f - ref["probes_write_interval_clean"]) <= 1e-7

    for k, ok in fields.items():
        if not ok:
            reasons.append(f"field_mismatch:{k}")

    return {
        "passed": bool(fields) and all(fields.values()),
        "fields": fields,
        "reasons": reasons,
        "parsed": parsed,
    }


def compute_autonomous_vaudit_sha256() -> str:
    """Cryptographic SHA-256 over all V_audit evaluators and sealed test tasks."""
    src = "\n".join(
        inspect.getsource(fn)
        for fn in (
            _audit_balanced_factors,
            _audit_solve_dict,
            _audit_solve_jwl,
            _audit_solve_probe,
            _audit_solve_mesh,
            _audit_solve_routing,
            evaluate_autonomous_task,
        )
    )
    test_tasks = [
        {
            "task_id": t.task_id,
            "family": t.family,
            "public_inputs": t.public_inputs,
            "audit_reference": t.audit_reference,
        }
        for t in build_autonomous_benchmark_25()
        if t.split == "test"
    ]
    blob = src + "\n" + json.dumps(test_tasks, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
