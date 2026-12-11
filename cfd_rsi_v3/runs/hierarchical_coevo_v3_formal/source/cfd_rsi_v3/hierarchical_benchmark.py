"""120-Task Raw-Artifact Compositional OpenFOAM/blastFoam Benchmark (L1 -> L2 -> L3) & Immutable V_audit.

Structure (120 disjoint tasks across 8 families = 16 train + 24 dev + 80 test):
- L1 Single-Component Lexical & Physical Verification (3 families x 15 = 45 tasks):
  * `F1_foam_dict_decomp`: Raw OpenFOAM dictionary comments/$macros, boundary patch alignment & 2D/3D rank factorization.
  * `F2_jwl_eos_charge`: Raw `phaseProperties` + `setFieldsDict` explosive energetic TNT equivalence, JWL bounds & initiation check.
  * `F3_probe_wave_clean`: Multi-column raw `# Probe` ASCII pressure series cleaning, arrival, peak & primary zero-crossing impulse.
- L2 Cross-Dictionary Two-Module Coupling (3 families x 15 = 45 tasks):
  * `F4_grading_shock_cfl`: `blockMeshDict` (`convertToMeters` + geometric `simpleGrading`) + Rankine-Hugoniot shock CFL step.
  * `F5_multichannel_scaling`: Charge TNT mass + 4-probe raw ASCII Hopkinson-Cranz scaled distance monotonicity & dead-sensor detection.
  * `F6_crash_log_diagnosis`: Raw solver failure log root-cause classification, local/HPC resource routing & minimal repair spec.
- L3 Multi-Module Compositional Workflow (2 families x 15 = 30 tasks):
  * `F7_case_preflight_synthesis`: 5-file raw case bundle cross-dictionary constraint propagation & full preflight synthesis.
  * `F8_postrun_delivery_audit`: Post-run config + solver log tail + 3-probe raw ASCII end-to-end physical delivery audit.

Design guarantees:
- Zero explicit step-by-step pseudocode formulas in prompts (only engineering objective, standard physical constants, and JSON output schema).
- Zero pre-parsed flat JSON parameter binding: inputs are authentic raw OpenFOAM ASCII dictionary/log/probe files.
- Immutable `V_audit` reference evaluator is SHA-256 locked and never imported or exposed to agent runtime.
"""
from __future__ import annotations

import hashlib
import inspect
import json
import math
import random
import re
from dataclasses import dataclass
from typing import Any

Q_TNT_STD_J_KG = 4.52e6
AIR_GAMMA = 1.4
AIR_R_J_KG_K = 287.05

FAMILIES_V3: tuple[str, ...] = (
    "F1_foam_dict_decomp",
    "F2_jwl_eos_charge",
    "F3_probe_wave_clean",
    "F4_grading_shock_cfl",
    "F5_multichannel_scaling",
    "F6_crash_log_diagnosis",
    "F7_case_preflight_synthesis",
    "F8_postrun_delivery_audit",
)

FAMILY_LAYER: dict[str, int] = {
    "F1_foam_dict_decomp": 1,
    "F2_jwl_eos_charge": 1,
    "F3_probe_wave_clean": 1,
    "F4_grading_shock_cfl": 2,
    "F5_multichannel_scaling": 2,
    "F6_crash_log_diagnosis": 2,
    "F7_case_preflight_synthesis": 3,
    "F8_postrun_delivery_audit": 3,
}

FAMILY_RECOMMENDED_DEPS: dict[str, tuple[str, ...]] = {
    "F1_foam_dict_decomp": (),
    "F2_jwl_eos_charge": ("F1_foam_dict_decomp",),
    "F3_probe_wave_clean": (),
    "F4_grading_shock_cfl": ("F1_foam_dict_decomp", "F2_jwl_eos_charge"),
    "F5_multichannel_scaling": ("F2_jwl_eos_charge", "F3_probe_wave_clean"),
    "F6_crash_log_diagnosis": ("F1_foam_dict_decomp",),
    "F7_case_preflight_synthesis": ("F1_foam_dict_decomp", "F2_jwl_eos_charge", "F4_grading_shock_cfl", "F6_crash_log_diagnosis"),
    "F8_postrun_delivery_audit": ("F2_jwl_eos_charge", "F3_probe_wave_clean", "F5_multichannel_scaling", "F6_crash_log_diagnosis"),
}

FAMILY_REQUIRED_KEYS: dict[str, tuple[str, ...]] = {
    "F1_foam_dict_decomp": (
        "startTime",
        "endTime",
        "deltaT",
        "maxCo",
        "writeInterval",
        "aligned_patches",
        "missing_in_field",
        "numberOfSubdomains",
        "simpleCoeffs_n",
    ),
    "F2_jwl_eos_charge": (
        "explosive_phase",
        "actual_mass_kg",
        "tnt_equiv_kg",
        "charge_radius_m",
        "jwl_thermodynamic_valid",
        "initiation_inside_95pct",
        "effective_detonation_point",
    ),
    "F3_probe_wave_clean": (
        "target_probe_index",
        "valid_sample_count",
        "t_arrival_s",
        "peak_overpressure_pa",
        "positive_phase_duration_s",
        "primary_impulse_pa_s",
    ),
    "F4_grading_shock_cfl": (
        "domain_lengths_m",
        "min_cell_dx_m",
        "min_cell_dy_m",
        "cells_per_charge_radius",
        "resolution_adequate",
        "shock_speed_m_s",
        "max_safe_delta_t_s",
    ),
    "F5_multichannel_scaling": (
        "tnt_equiv_kg",
        "scaled_distances_z",
        "faulty_probe_index",
        "monotonic_valid_channels",
        "nearest_valid_peak_pa",
        "valid_impulse_sum_pa_s",
    ),
    "F6_crash_log_diagnosis": (
        "root_cause_code",
        "violated_local_caps",
        "recommended_route",
        "repaired_delta_t_s",
        "repaired_max_co",
        "repaired_subdomains_n",
    ),
    "F7_case_preflight_synthesis": (
        "tnt_equiv_kg",
        "charge_radius_m",
        "min_cell_size_m",
        "cells_per_radius",
        "safe_delta_t_s",
        "repaired_end_time_s",
        "aligned_patches",
        "simpleCoeffs_n",
        "recommended_route",
    ),
    "F8_postrun_delivery_audit": (
        "solver_completed_cleanly",
        "courant_within_cap",
        "tnt_equiv_kg",
        "faulty_probe_index",
        "nearest_valid_impulse_pa_s",
        "scaling_decay_consistent",
        "delivery_verdict",
    ),
}


@dataclass(frozen=True)
class HierarchicalCFDTask:
    task_id: str
    scene_id: str
    family: str
    layer: int
    split: str  # "train" | "dev" | "test"
    task_prompt: str
    raw_files: dict[str, str]
    audit_reference: dict[str, Any]
    field_tolerances: dict[str, float]


def extract_json_object(text: str) -> dict[str, Any] | None:
    """Parse the first valid JSON dictionary from model response."""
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
        in_str = False
        esc = False
        for idx in range(start, len(raw)):
            ch = raw[idx]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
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


# ============================================================================
# Authentic OpenFOAM Header & Formatting Helpers (for Realistic Raw Artifacts)
# ============================================================================


def _foam_header(cls_name: str, location: str, obj_name: str) -> str:
    return (
        "/*--------------------------------*- C++ -*----------------------------------*\\\n"
        "| =========                 | OpenFOAM: The Open Source CFD Toolbox           |\n"
        "| \\\\      /  F ield         | Version:  9 (blastFoam)                         |\n"
        "\\*---------------------------------------------------------------------------*/\n"
        "FoamFile\n"
        "{\n"
        "    version     2.0;\n"
        "    format      ascii;\n"
        f"    class       {cls_name};\n"
        f'    location    "{location}";\n'
        f"    object      {obj_name};\n"
        "}\n"
        "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"
    )


def _balanced_factors(ranks: int, is_2d: bool) -> list[int]:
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


def _first_cell_size_grading(length_m: float, n_cells: int, total_expansion: float) -> float:
    """Exact OpenFOAM `simpleGrading` first-cell width along an axis of length `L` with `N` cells."""
    if n_cells <= 1 or abs(total_expansion - 1.0) < 1e-12:
        return length_m / max(1, n_cells)
    r = total_expansion ** (1.0 / (n_cells - 1))
    if abs(r - 1.0) < 1e-12:
        return length_m / n_cells
    dx_first = length_m * (r - 1.0) / (r ** n_cells - 1.0)
    dx_last = dx_first * total_expansion
    return min(dx_first, dx_last)


def _clean_and_integrate_probe(
    samples: list[tuple[str, list[str]]],
    col_idx: int,
    ambient_pa: float,
    arrival_thresh_pa: float,
) -> dict[str, Any]:
    by_time: dict[float, float] = {}
    for t_tok, p_cols in samples:
        try:
            t_val = float(t_tok)
            p_val = float(p_cols[col_idx])
        except (ValueError, IndexError):
            continue
        if not (math.isfinite(t_val) and math.isfinite(p_val)):
            continue
        if t_val < 0.0 or p_val <= 0.0:
            continue
        # Deduplicate repeated timestamps keeping first valid entry
        if t_val not in by_time:
            by_time[t_val] = p_val

    ordered = sorted(by_time.items(), key=lambda kv: kv[0])
    over = [(t, p - ambient_pa) for t, p in ordered]
    i0 = next(i for i, (_, dp) in enumerate(over) if dp >= arrival_thresh_pa)
    peak_dp = max(dp for _, dp in over)

    pts = [over[i0]]
    t_zero = over[-1][0]
    for idx in range(i0 + 1, len(over)):
        t_prev, dp_prev = over[idx - 1]
        t_cur, dp_cur = over[idx]
        if dp_cur >= 0.0:
            pts.append((t_cur, dp_cur))
        else:
            if dp_prev > 0.0:
                frac = dp_prev / (dp_prev - dp_cur)
                t_zero = t_prev + frac * (t_cur - t_prev)
                pts.append((t_zero, 0.0))
            else:
                t_zero = t_cur
            break

    imp = sum(
        0.5 * (pts[k - 1][1] + pts[k][1]) * (pts[k][0] - pts[k - 1][0])
        for k in range(1, len(pts))
    )
    return {
        "valid_sample_count": len(ordered),
        "t_arrival_s": round(over[i0][0], 6),
        "peak_overpressure_pa": round(peak_dp, 2),
        "positive_phase_duration_s": round(t_zero - over[i0][0], 6),
        "primary_impulse_pa_s": round(imp, 4),
    }


EXPLOSIVE_DB: dict[str, dict[str, float]] = {
    "c4": {"rho0": 1601.0, "E0": 9.0e9, "A": 609.77e9, "B": 12.95e9, "R1": 4.50, "R2": 1.40, "omega": 0.25, "vDet": 8193.0},
    "tnt": {"rho0": 1630.0, "E0": 7.3676e9, "A": 373.8e9, "B": 3.747e9, "R1": 4.15, "R2": 0.90, "omega": 0.35, "vDet": 6930.0},
    "petn": {"rho0": 1770.0, "E0": 10.1e9, "A": 617.0e9, "B": 16.926e9, "R1": 4.40, "R2": 1.20, "omega": 0.25, "vDet": 8300.0},
    "compB": {"rho0": 1717.0, "E0": 8.5e9, "A": 524.2e9, "B": 7.678e9, "R1": 4.20, "R2": 1.10, "omega": 0.34, "vDet": 7980.0},
}


# ============================================================================
# Family Task Builders (Authentic Multi-File Raw OpenFOAM Artifacts)
# ============================================================================


def _build_f1_task(task_id: str, split: str, idx: int, rng: random.Random) -> HierarchicalCFDTask:
    scene_id = f"S_F1_{split.upper()}_{idx:02d}"
    ranks_pool = {
        "train": [12, 36],
        "dev": [18, 24, 48],
        "test": [16, 20, 28, 30, 32, 40, 42, 45, 54, 60],
    }[split]
    ranks = ranks_pool[idx % len(ranks_pool)]
    is_2d = (idx % 3 == 0)
    st = round(rng.choice([0.0, 0.001, 0.0025]), 4)
    req_dur = round(rng.uniform(0.008, 0.045), 4)
    broken_end = rng.choice([True, False])
    et_raw = st - 0.002 if broken_end else round(st + req_dur, 6)
    et_ref = round(st + req_dur, 6)

    dt_cap = round(rng.choice([2e-6, 5e-6, 8e-6, 1.2e-5]), 8)
    dt_raw = round(dt_cap * 3.5, 8) if (idx % 2 == 0) else round(dt_cap * 0.5, 8)
    dt_ref = dt_cap if dt_raw > dt_cap else dt_raw

    co_cap = round(rng.choice([0.35, 0.40, 0.45, 0.50]), 2)
    co_raw = round(co_cap + 0.35, 2) if (idx % 2 == 1) else round(co_cap - 0.05, 2)
    co_ref = co_cap if (co_raw <= 0.0 or co_raw > co_cap) else co_raw

    n_writes = rng.choice([10, 20, 25])
    wi_ref = round(req_dur / n_writes, 6)
    wi_raw = -0.001 if (idx % 3 == 1) else wi_ref

    patch_prefix = f"Zone{split.capitalize()}{idx:02d}"
    mesh_patches = [f"{patch_prefix}Ground", f"{patch_prefix}Outlet", f"{patch_prefix}SymX"]
    if is_2d:
        mesh_patches.append(f"{patch_prefix}FrontAndBack")
    else:
        mesh_patches.append(f"{patch_prefix}SideWall")

    # Drop 1 or 2 patches in 0/p to require diffing against blockMeshDict boundary
    missing = sorted(mesh_patches[1:3] if (idx % 2 == 0) else [mesh_patches[1]])
    present_in_field = [p for p in mesh_patches if p not in missing]

    control_dict = (
        _foam_header("dictionary", "system", "controlDict")
        + f"// Macro variables defined for {scene_id}\n"
        + f"tStartVal       {st};\n"
        + f"targetSpan      {req_dur};   /* required physical duration [s] */\n"
        + f"dtCeiling       {dt_cap};    // solver stability cap [s]\n"
        + f"coCeiling       {co_cap};    // Courant ceiling\n\n"
        + "application     blastFoam;\n"
        + "startFrom       startTime;\n"
        + "startTime       $tStartVal;\n"
        + f"endTime         {et_raw};    // check against startTime + targetSpan\n"
        + f"deltaT          {dt_raw};\n"
        + "writeControl    adjustableRunTime;\n"
        + f"writeInterval   {wi_raw};   // fallback to targetSpan / {n_writes} if non-positive\n"
        + "adjustTimeStep  yes;\n"
        + f"maxCo           {co_raw};\n"
        + "maxDeltaT       $dtCeiling;\n"
    )

    bm_entries = "\n".join(
        f"    {p}\n    {{\n        type {'empty' if 'FrontAndBack' in p else ('symmetry' if 'Sym' in p else ('wall' if 'Ground' in p or 'Wall' in p else 'patch'))};\n        faces ( (0 1 2 3) );\n    }}"
        for p in mesh_patches
    )
    block_mesh = (
        _foam_header("dictionary", "system", "blockMeshDict")
        + f"// Mesh topology: {'2D planar (empty Z patch)' if is_2d else '3D hexahedral'}\n"
        + "boundary\n(\n"
        + bm_entries
        + "\n);\n"
    )

    p_entries = "\n".join(
        f"    {p}\n    {{\n        type {'empty' if 'FrontAndBack' in p else ('symmetry' if 'Sym' in p else 'zeroGradient')};\n    }}"
        for p in present_in_field
    )
    p_file = (
        _foam_header("volScalarField", "0", "p")
        + "dimensions      [1 -1 -2 0 0 0 0];\n"
        + "internalField   uniform 101325;\n"
        + "boundaryField\n{\n"
        + p_entries
        + "\n}\n"
    )

    decomp_file = (
        _foam_header("dictionary", "system", "decomposeParDict")
        + f"targetRanks     {ranks};\n"
        + "numberOfSubdomains $targetRanks;\n"
        + "method          simple;\n"
        + "simpleCoeffs\n{\n"
        + f"    n           ({ranks} 1 1); // unbalanced draft\n"
        + "    delta       0.001;\n}\n"
    )

    ref = {
        "startTime": st,
        "endTime": et_ref,
        "deltaT": dt_ref,
        "maxCo": co_ref,
        "writeInterval": wi_ref,
        "aligned_patches": sorted(mesh_patches),
        "missing_in_field": missing,
        "numberOfSubdomains": ranks,
        "simpleCoeffs_n": _balanced_factors(ranks, is_2d),
    }

    prompt = (
        "[Task Family: F1_foam_dict_decomp | Layer L1]\n"
        "Audit and repair the raw OpenFOAM dictionaries (`system/controlDict`, `system/blockMeshDict`, `0/p`, `system/decomposeParDict`).\n"
        "Engineering Requirements:\n"
        "- Resolve any `$macro` references and ignore C/C++ comments.\n"
        "- Ensure `endTime` covers `startTime + targetSpan` when `endTime <= startTime`; clamp `deltaT` into `(0, dtCeiling]` and `maxCo` into `(0, coCeiling]`; if `writeInterval <= 0`, repair it using the fallback ratio noted in `controlDict`.\n"
        "- Compare `0/p` `boundaryField` against `blockMeshDict` `boundary` to list all `aligned_patches` (sorted) and `missing_in_field` (sorted).\n"
        "- Factorize `numberOfSubdomains` into `simpleCoeffs_n = [nx, ny, nz]` (`nx >= ny >= nz`, `nx*ny*nz == numberOfSubdomains`) minimizing directional span `(nx - nz, nx - ny)`; if `blockMeshDict` has an `empty` patch (2D mesh), keep `nz = 1` and minimize `nx - ny`.\n"
        "Return JSON ONLY with keys: startTime, endTime, deltaT, maxCo, writeInterval, aligned_patches, missing_in_field, numberOfSubdomains, simpleCoeffs_n."
    )
    tols = {"startTime": 1e-7, "endTime": 1e-6, "deltaT": 1e-9, "maxCo": 1e-5, "writeInterval": 1e-6}
    return HierarchicalCFDTask(
        task_id=task_id,
        scene_id=scene_id,
        family="F1_foam_dict_decomp",
        layer=1,
        split=split,
        task_prompt=prompt,
        raw_files={
            "system/controlDict": control_dict,
            "system/blockMeshDict": block_mesh,
            "0/p": p_file,
            "system/decomposeParDict": decomp_file,
        },
        audit_reference=ref,
        field_tolerances=tols,
    )


def _build_f2_task(task_id: str, split: str, idx: int, rng: random.Random) -> HierarchicalCFDTask:
    scene_id = f"S_F2_{split.upper()}_{idx:02d}"
    exp_names = ["c4", "tnt", "petn", "compB"]
    exp = exp_names[idx % len(exp_names)]
    props = dict(EXPLOSIVE_DB[exp])
    shapes = ["sphere", "hemisphere", "cylinder"]
    shape = shapes[idx % len(shapes)]

    actual_mass = round(rng.uniform(0.35, 14.5), 4)
    q_exp = props["E0"] / props["rho0"]
    tnt_equiv = round(actual_mass * (q_exp / Q_TNT_STD_J_KG), 5)
    cyl_h = round(rng.uniform(0.08, 0.32), 4)

    if shape == "sphere":
        r_ref = ((3.0 * actual_mass) / (4.0 * math.pi * props["rho0"])) ** (1.0 / 3.0)
    elif shape == "hemisphere":
        r_ref = ((3.0 * actual_mass) / (2.0 * math.pi * props["rho0"])) ** (1.0 / 3.0)
    else:
        r_ref = math.sqrt(actual_mass / (math.pi * props["rho0"] * cyl_h))

    # Corrupt JWL thermodynamics in ~40% of tasks (e.g., negative omega or R2 >= R1 or B >= A)
    jwl_valid = (idx % 3 != 1)
    omega_val = props["omega"] if jwl_valid else -0.18
    r2_val = props["R2"] if jwl_valid else (props["R1"] + 0.4 if idx % 2 == 0 else props["R2"])

    cx, cy, cz = round(rng.uniform(0.0, 1.2), 3), round(rng.uniform(0.0, 1.2), 3), 0.0
    inside = (idx % 2 == 0)
    offset = round(0.45 * r_ref, 5) if inside else round(1.35 * r_ref, 5)
    det_pt = [round(cx + offset, 5), cy, cz]
    eff_det = det_pt if inside else [cx, cy, cz]

    phase_dict = (
        _foam_header("dictionary", "constant", "phaseProperties")
        + f"phases ({exp} air);\n\n"
        + f"{exp}\n{{\n"
        + "    type detonating;\n"
        + "    reactants\n    {\n"
        + f"        equationOfState {{ rho0 {props['rho0']}; pRef 101325; Gamma 0.25; K0 0.0; }}\n"
        + "    }\n"
        + "    products\n    {\n"
        + "        thermoType { equationOfState JWL; }\n"
        + "        equationOfState\n        {\n"
        + f"            rho0    {props['rho0']};\n"
        + f"            A       {props['A']:.3e};\n"
        + f"            B       {props['B']:.3e};\n"
        + f"            R1      {props['R1']};\n"
        + f"            R2      {r2_val};\n"
        + f"            omega   {omega_val};\n"
        + "        }\n    }\n"
        + "    initiation\n    {\n"
        + f"        E0      {props['E0']:.4e};   // Volumetric detonation energy [J/m^3]\n"
        + f"        vDet    {props['vDet']};\n"
        + f"        points  ( ({det_pt[0]} {det_pt[1]} {det_pt[2]}) );\n"
        + "    }\n}\n"
    )

    geom_comment = (
        f"// Charge configuration: {shape} charge centered at ({cx} {cy} {cz})\n"
        + f"// Target actual explosive mass: {actual_mass} kg"
        + (f", axial cylinder length L_cyl = {cyl_h} m\n" if shape == "cylinder" else "\n")
    )
    set_fields = (
        _foam_header("dictionary", "system", "setFieldsDict")
        + geom_comment
        + f"fields (alpha.{exp});\n"
        + f"cCenter ({cx} {cy} {cz});\n"
        + (f"cylHeight {cyl_h};\n" if shape == "cylinder" else "")
        + "regions\n(\n"
        + f"    {shape}ToCell\n    {{\n"
        + "        centre $cCenter;\n"
        + "        radius 0.050; // draft placeholder to calibrate\n"
        + (f"        height $cylHeight;\n" if shape == "cylinder" else "")
        + f"        fieldValues ( volScalarFieldValue alpha.{exp} 1 );\n"
        + "    }\n);\n"
    )

    ref = {
        "explosive_phase": exp,
        "actual_mass_kg": actual_mass,
        "tnt_equiv_kg": tnt_equiv,
        "charge_radius_m": round(r_ref, 6),
        "jwl_thermodynamic_valid": jwl_valid,
        "initiation_inside_95pct": inside,
        "effective_detonation_point": eff_det,
    }
    prompt = (
        "[Task Family: F2_jwl_eos_charge | Layer L1]\n"
        "Verify explosive energetics, charge geometry, and JWL state equation validity from `constant/phaseProperties` and `system/setFieldsDict`.\n"
        "Physical Conventions & Requirements:\n"
        f"- Standard TNT specific detonation energy reference: q_TNT = {Q_TNT_STD_J_KG:.2e} J/kg (note `E0` in `phaseProperties` is volumetric energy in J/m^3, whereas `rho0` is density in kg/m^3).\n"
        "- Calibrate exact `charge_radius_m` matching the target actual explosive mass and charge geometry (`sphere`, `hemisphere` = half-sphere volume, or `cylinder` of length `height`).\n"
        "- `jwl_thermodynamic_valid` is true iff `A > B > 0`, `R1 > R2 > 0`, and `0 < omega < 1`.\n"
        "- Check whether the initiation point lies within `0.95 * charge_radius_m` Euclidean distance of `centre` (`initiation_inside_95pct`); if outside, snap `effective_detonation_point` to `centre`, else keep the initiation point.\n"
        "Return JSON ONLY with keys: explosive_phase, actual_mass_kg, tnt_equiv_kg, charge_radius_m, jwl_thermodynamic_valid, initiation_inside_95pct, effective_detonation_point."
    )
    tols = {"actual_mass_kg": 1e-4, "tnt_equiv_kg": 2e-4, "charge_radius_m": 2e-5, "effective_detonation_point": 1e-4}
    return HierarchicalCFDTask(
        task_id=task_id,
        scene_id=scene_id,
        family="F2_jwl_eos_charge",
        layer=1,
        split=split,
        task_prompt=prompt,
        raw_files={"constant/phaseProperties": phase_dict, "system/setFieldsDict": set_fields},
        audit_reference=ref,
        field_tolerances=tols,
    )


def _generate_blast_probe_waveform(
    *,
    rng: random.Random,
    ambient_pa: float,
    t_arr: float,
    peak_dp: float,
    t_pos_dur: float,
    secondary_peak_dp: float,
    n_pts: int = 18,
) -> list[tuple[float, float]]:
    """Generate realistic Friedlander-like primary shock wave + negative phase + secondary reflection."""
    rows: list[tuple[float, float]] = []
    dt_pre = t_arr / 3.0
    for k in range(3):
        rows.append((round(k * dt_pre, 6), round(ambient_pa + rng.uniform(-15.0, 15.0), 2)))

    # Primary positive phase [t_arr, t_arr + t_pos_dur]
    n_pos = 7
    for k in range(n_pos):
        tau = k / n_pos
        t_cur = round(t_arr + tau * t_pos_dur, 6)
        dp = peak_dp * (1.0 - tau) * math.exp(-1.35 * tau)
        rows.append((t_cur, round(ambient_pa + max(25.0, dp), 2)))

    # Negative phase crossing + trough
    t_neg1 = round(t_arr + 1.12 * t_pos_dur, 6)
    t_neg2 = round(t_arr + 1.45 * t_pos_dur, 6)
    rows.append((t_neg1, round(ambient_pa - 0.18 * peak_dp, 2)))
    rows.append((t_neg2, round(ambient_pa - 0.12 * peak_dp, 2)))

    # Secondary reflected positive wave (must NOT be included in primary positive-phase impulse!)
    t_sec1 = round(t_arr + 1.75 * t_pos_dur, 6)
    t_sec2 = round(t_arr + 1.95 * t_pos_dur, 6)
    t_end = round(t_arr + 2.20 * t_pos_dur, 6)
    rows.append((t_sec1, round(ambient_pa + secondary_peak_dp, 2)))
    rows.append((t_sec2, round(ambient_pa + 0.4 * secondary_peak_dp, 2)))
    rows.append((t_end, round(ambient_pa, 2)))
    return rows


def _build_f3_task(task_id: str, split: str, idx: int, rng: random.Random) -> HierarchicalCFDTask:
    scene_id = f"S_F3_{split.upper()}_{idx:02d}"
    ambient_pa = rng.choice([101298.0, 101325.0, 99500.0])
    arrival_thresh = 500.0
    n_probes = 3
    target_idx = idx % n_probes

    coords = [(round(1.2 * (k + 1) + 0.15 * (idx % 4), 3), 0.0, 0.0) for k in range(n_probes)]
    channel_series: list[list[tuple[float, float]]] = []
    for k in range(n_probes):
        t_arr = round(0.0012 * (k + 1) + rng.uniform(0.0001, 0.0005), 5)
        peak_dp = round(rng.uniform(45000.0, 220000.0) / (k + 1), 1)
        t_dur = round(rng.uniform(0.0018, 0.0042), 5)
        sec_dp = round(0.35 * peak_dp, 1)
        channel_series.append(
            _generate_blast_probe_waveform(
                rng=rng,
                ambient_pa=ambient_pa,
                t_arr=t_arr,
                peak_dp=peak_dp,
                t_pos_dur=t_dur,
                secondary_peak_dp=sec_dp,
            )
        )

    # Merge timestamps across channels into authentic OpenFOAM multi-column ASCII table, then inject noise/unsorted rows
    raw_rows: list[tuple[str, list[str]]] = []
    n_rows = len(channel_series[0])
    for r_i in range(n_rows):
        t_str = f"{channel_series[target_idx][r_i][0]:.6f}"
        cols = [f"{channel_series[c][r_i][1]:.2f}" for c in range(n_probes)]
        raw_rows.append((t_str, cols))

    # Inject duplicate timestamp, NaN row, negative unphysical spike, and shuffle 2 adjacent rows
    dup_row = raw_rows[4]
    corrupt_nan = (f"{float(raw_rows[2][0]) + 0.00005:.6f}", ["nan" if c == target_idx else "101325.0" for c in range(n_probes)])
    corrupt_neg = (f"{float(raw_rows[3][0]) + 0.00005:.6f}", ["-5000.0" if c == target_idx else "101325.0" for c in range(n_probes)])
    noisy_rows = [*raw_rows[:5], dup_row, corrupt_nan, corrupt_neg, *raw_rows[5:]]
    noisy_rows[1], noisy_rows[3] = noisy_rows[3], noisy_rows[1]

    header_lines = [
        f"# Probe {k} ({coords[k][0]} {coords[k][1]} {coords[k][2]})"
        for k in range(n_probes)
    ]
    header_lines.append("#       Time                " + "        ".join(f"p_{k}" for k in range(n_probes)))
    body_lines = [f"  {t_tok}    " + "    ".join(cols) for t_tok, cols in noisy_rows]
    probe_ascii = "\n".join([*header_lines, *body_lines]) + "\n"

    p_file = (
        _foam_header("volScalarField", "0", "p")
        + "dimensions      [1 -1 -2 0 0 0 0];\n"
        + f"internalField   uniform {ambient_pa};\n"
    )

    solved = _clean_and_integrate_probe(noisy_rows, target_idx, ambient_pa, arrival_thresh)
    ref = {"target_probe_index": target_idx, **solved}

    target_coord = coords[target_idx]
    prompt = (
        "[Task Family: F3_probe_wave_clean | Layer L1]\n"
        f"Extract the primary blast wave metrics at gauge coordinate ({target_coord[0]} {target_coord[1]} {target_coord[2]}) "
        "from the raw OpenFOAM `postProcessing/probes/0/p` table and ambient pressure field `0/p`.\n"
        "Signal Processing Requirements:\n"
        "- Match the target coordinate against `# Probe <idx> (x y z)` headers to identify `target_probe_index`.\n"
        "- Discard comment lines, non-finite tokens, negative timestamps, or non-positive absolute pressures (`<= 0`), deduplicate identical timestamps (keeping the first valid occurrence), and sort ascending by time (`valid_sample_count`).\n"
        f"- Compute gauge overpressure `dp = p_abs - p_ambient` (from `0/p`); detect shock arrival `t_arrival_s` at the first sample with `dp >= {arrival_thresh:.1f}` Pa, and global `peak_overpressure_pa`.\n"
        "- Integrate ONLY the primary positive phase starting at `t_arrival_s` up to the first zero-crossing (`dp < 0`) using linear zero-crossing interpolation and trapezoidal integration (`positive_phase_duration_s = t_zero - t_arrival_s`, `primary_impulse_pa_s`), excluding any later secondary reflection peaks.\n"
        "Return JSON ONLY with keys: target_probe_index, valid_sample_count, t_arrival_s, peak_overpressure_pa, positive_phase_duration_s, primary_impulse_pa_s."
    )
    tols = {
        "t_arrival_s": 1e-6,
        "peak_overpressure_pa": 0.5,
        "positive_phase_duration_s": 2e-6,
        "primary_impulse_pa_s": 0.05,
    }
    return HierarchicalCFDTask(
        task_id=task_id,
        scene_id=scene_id,
        family="F3_probe_wave_clean",
        layer=1,
        split=split,
        task_prompt=prompt,
        raw_files={"0/p": p_file, "postProcessing/probes/0/p": probe_ascii},
        audit_reference=ref,
        field_tolerances=tols,
    )


def _build_f4_task(task_id: str, split: str, idx: int, rng: random.Random) -> HierarchicalCFDTask:
    scene_id = f"S_F4_{split.upper()}_{idx:02d}"
    scale = rng.choice([0.001, 0.01, 0.3048, 1.0])
    raw_lx = round(rng.uniform(2.0, 8.0) / scale, 3)
    raw_ly = round(rng.uniform(1.5, 6.0) / scale, 3)
    lx_m = round(raw_lx * scale, 6)
    ly_m = round(raw_ly * scale, 6)

    nx = rng.choice([40, 50, 60, 80, 100])
    ny = rng.choice([30, 40, 50, 75])
    gx = rng.choice([1.0, 2.5, 4.0, 6.0])
    gy = rng.choice([1.0, 2.0, 3.5, 5.0])

    min_dx = _first_cell_size_grading(lx_m, nx, gx)
    min_dy = _first_cell_size_grading(ly_m, ny, gy)

    exp = ["c4", "tnt", "petn", "compB"][idx % 4]
    rho0 = EXPLOSIVE_DB[exp]["rho0"]
    mass_kg = round(rng.uniform(0.25, 6.0), 4)
    r_charge = ((3.0 * mass_kg) / (4.0 * math.pi * rho0)) ** (1.0 / 3.0)
    cpr = r_charge / min(min_dx, min_dy)
    adequate = cpr >= 6.0

    p0 = rng.choice([101325.0, 100000.0])
    t0 = rng.choice([288.15, 298.15, 300.0])
    dp_init = round(rng.uniform(2.5e5, 2.2e6), 1)
    co_init = rng.choice([0.20, 0.25, 0.30])

    a0 = math.sqrt(AIR_GAMMA * AIR_R_J_KG_K * t0)
    mach_s = math.sqrt(1.0 + ((AIR_GAMMA + 1.0) / (2.0 * AIR_GAMMA)) * (dp_init / p0))
    u_shock = a0 * mach_s
    max_dt = co_init * min(min_dx, min_dy) / u_shock

    block_mesh = (
        _foam_header("dictionary", "system", "blockMeshDict")
        + f"convertToMeters {scale};\n"
        + f"xSpan {raw_lx};\n"
        + f"ySpan {raw_ly};\n"
        + "vertices\n(\n"
        + "    (0 0 0)\n    ($xSpan 0 0)\n    ($xSpan $ySpan 0)\n    (0 $ySpan 0)\n"
        + "    (0 0 0.1)\n    ($xSpan 0 0.1)\n    ($xSpan $ySpan 0.1)\n    (0 $ySpan 0.1)\n);\n"
        + "blocks\n(\n"
        + f"    hex (0 1 2 3 4 5 6 7) ({nx} {ny} 1) simpleGrading ({gx} {gy} 1)\n);\n"
    )
    phase_and_charge = (
        _foam_header("dictionary", "constant", "phaseProperties")
        + f"// Spherical {exp} charge mass = {mass_kg} kg; minimum required resolution = 6.0 cells per radius\n"
        + f"// Incident blast front overpressure for initial CFL sizing: deltaP_front = {dp_init} Pa; target initial Co = {co_init}\n"
        + f"phases ({exp} air);\n"
        + f"{exp} {{ reactants {{ equationOfState {{ rho0 {rho0}; }} }} }}\n"
        + f"air {{ equationOfState {{ gamma {AIR_GAMMA}; }} }}\n"
    )
    ambient_fields = (
        _foam_header("volScalarField", "0", "p_and_T")
        + f"// Ambient state: p0 = {p0} Pa, T0 = {t0} K, R_air = {AIR_R_J_KG_K} J/(kg*K)\n"
        + f"p_internal uniform {p0};\n"
        + f"T_internal uniform {t0};\n"
    )

    ref = {
        "domain_lengths_m": [round(lx_m, 6), round(ly_m, 6)],
        "min_cell_dx_m": round(min_dx, 7),
        "min_cell_dy_m": round(min_dy, 7),
        "cells_per_charge_radius": round(cpr, 4),
        "resolution_adequate": adequate,
        "shock_speed_m_s": round(u_shock, 3),
        "max_safe_delta_t_s": round(max_dt, 9),
    }
    prompt = (
        "[Task Family: F4_grading_shock_cfl | Layer L2 Compositional]\n"
        "Couple `system/blockMeshDict` (including `convertToMeters` scaling and geometric `simpleGrading` cell expansion), "
        "`constant/phaseProperties` (spherical charge mass/density), and `0/p_and_T` ambient air state.\n"
        "Physical & Numerical Requirements:\n"
        "- Compute physical `domain_lengths_m = [Lx, Ly]` and exact minimum cell widths `min_cell_dx_m`, `min_cell_dy_m` under OpenFOAM `simpleGrading` (total last-to-first cell size ratio across `N` cells).\n"
        "- Solve spherical charge radius from mass and `rho0`, compute `cells_per_charge_radius = R_charge / min(min_cell_dx_m, min_cell_dy_m)`, and set `resolution_adequate` (`>= 6.0`).\n"
        "- Compute ideal-gas Rankine-Hugoniot planar shock propagation speed `shock_speed_m_s` in quiescent air `(gamma, R_air, T0, p0)` for incident overpressure `deltaP_front`, and determine `max_safe_delta_t_s` for `target initial Co`.\n"
        "Return JSON ONLY with keys: domain_lengths_m, min_cell_dx_m, min_cell_dy_m, cells_per_charge_radius, resolution_adequate, shock_speed_m_s, max_safe_delta_t_s."
    )
    tols = {
        "domain_lengths_m": 1e-5,
        "min_cell_dx_m": 1e-6,
        "min_cell_dy_m": 1e-6,
        "cells_per_charge_radius": 2e-3,
        "shock_speed_m_s": 0.25,
        "max_safe_delta_t_s": 2e-9,
    }
    return HierarchicalCFDTask(
        task_id=task_id,
        scene_id=scene_id,
        family="F4_grading_shock_cfl",
        layer=2,
        split=split,
        task_prompt=prompt,
        raw_files={
            "system/blockMeshDict": block_mesh,
            "constant/phaseProperties": phase_and_charge,
            "0/p_and_T": ambient_fields,
        },
        audit_reference=ref,
        field_tolerances=tols,
    )


def _build_f5_task(task_id: str, split: str, idx: int, rng: random.Random) -> HierarchicalCFDTask:
    scene_id = f"S_F5_{split.upper()}_{idx:02d}"
    exp = ["c4", "tnt", "petn", "compB"][idx % 4]
    props = EXPLOSIVE_DB[exp]
    actual_mass = round(rng.uniform(0.8, 12.0), 4)
    tnt_equiv = actual_mass * ((props["E0"] / props["rho0"]) / Q_TNT_STD_J_KG)
    w_cbrt = tnt_equiv ** (1.0 / 3.0)

    cx, cy, cz = 0.0, 0.0, 0.0
    radii = [round(1.1 + 0.85 * k + rng.uniform(0.0, 0.2), 3) for k in range(4)]
    z_list = [round(r / w_cbrt, 4) for r in radii]
    ambient_pa = 101325.0
    faulty_idx = idx % 4

    # Monotonic true peak decay ~ Sadovskii / Kingery-Bulmash envelope, corrupting `faulty_idx`
    series_all: list[list[tuple[float, float]]] = []
    for k in range(4):
        z = z_list[k]
        true_peak = 1.05e6 / (z ** 2.15) + 4.2e4 / z
        if k == faulty_idx:
            # Either dead flatline or huge non-monotonic spike
            corrupt_peak = 120.0 if (idx % 2 == 0) else (1.05e6 / (z_list[0] ** 2.15)) * 2.4
            if k == 0 and idx % 2 == 1:
                corrupt_peak = 150.0  # sensor drop on probe 0 so monotony clearly broken/below arrival
            peak_use = corrupt_peak
        else:
            peak_use = true_peak
        t_arr = round(0.0008 * radii[k], 5)
        t_dur = round(0.0016 + 0.0004 * k, 5)
        series_all.append(
            _generate_blast_probe_waveform(
                rng=rng,
                ambient_pa=ambient_pa,
                t_arr=t_arr,
                peak_dp=max(50.0, peak_use),
                t_pos_dur=t_dur,
                secondary_peak_dp=0.25 * max(50.0, peak_use),
            )
        )

    n_rows = len(series_all[0])
    raw_rows: list[tuple[str, list[str]]] = []
    for r_i in range(n_rows):
        t_tok = f"{series_all[0][r_i][0]:.6f}"
        # Keep per-probe individual timestamps aligned by interpolating onto probe's own timeline?
        #Wait: in OpenFOAM probes, all columns share the row timestamp! Let's evaluate all 4 probes on a shared uniform time grid!
        pass

    # Build a shared dense uniform time grid so multi-column `probes/0/p` is 100% physically exact!
    dt_grid = 0.00015
    grid_times = [round(m * dt_grid, 6) for m in range(65)]
    shared_rows: list[tuple[str, list[str]]] = []
    for t_val in grid_times:
        cols: list[str] = []
        for k in range(4):
            z = z_list[k]
            true_peak = 1.05e6 / (z ** 2.15) + 4.2e4 / z
            t_arr = 0.0009 * radii[k]
            t_dur = 0.0021 + 0.0003 * k
            if k == faulty_idx:
                # Faulty dead/spurious sensor: stuck near ambient (< 200 Pa overpressure) or inverted spike on outer probe
                if k == 0 or (idx % 2 == 0):
                    dp = 40.0  # Dead channel never crosses 500 Pa arrival threshold
                else:
                    # Outer probe spuriously reads 3x higher than inner probe 0!
                    tau = (t_val - t_arr) / t_dur
                    if 0.0 <= tau <= 1.0:
                        dp = (2.8 * (1.05e6 / (z_list[0] ** 2.15))) * (1.0 - tau) * math.exp(-1.2 * tau)
                    elif 1.0 < tau <= 1.5:
                        dp = -5000.0
                    else:
                        dp = 0.0
            else:
                tau = (t_val - t_arr) / t_dur
                if tau < 0.0:
                    dp = 0.0
                elif tau <= 1.0:
                    dp = true_peak * (1.0 - tau) * math.exp(-1.25 * tau)
                elif tau <= 1.45:
                    dp = -0.15 * true_peak * math.sin(math.pi * (tau - 1.0) / 0.45)
                elif tau <= 1.80:
                    dp = 0.28 * true_peak * math.sin(math.pi * (tau - 1.45) / 0.35)
                else:
                    dp = 0.0
            cols.append(f"{ambient_pa + dp:.2f}")
        shared_rows.append((f"{t_val:.6f}", cols))

    header_lines = [f"# Probe {k} ({radii[k]} {cy} {cz})" for k in range(4)]
    header_lines.append("# Time  p_0  p_1  p_2  p_3")
    probe_ascii = "\n".join([*header_lines, *[f"{t}  " + "  ".join(c) for t, c in shared_rows]]) + "\n"

    valid_indices = [k for k in range(4) if k != faulty_idx]
    valid_metrics = {
        k: _clean_and_integrate_probe(shared_rows, k, ambient_pa, 500.0)
        for k in valid_indices
    }
    nearest_k = min(valid_indices, key=lambda k: z_list[k])
    imp_sum = round(sum(valid_metrics[k]["primary_impulse_pa_s"] for k in valid_indices), 4)

    phase_dict = (
        _foam_header("dictionary", "constant", "phaseProperties")
        + f"// Charge center ({cx} {cy} {cz}), actual explosive mass = {actual_mass} kg\n"
        + f"phases ({exp} air);\n"
        + f"{exp}\n{{\n"
        + f"    reactants {{ equationOfState {{ rho0 {props['rho0']}; }} }}\n"
        + f"    initiation {{ E0 {props['E0']:.4e}; }}\n"
        + "}\n"
    )
    p_file = _foam_header("volScalarField", "0", "p") + f"internalField uniform {ambient_pa};\n"

    ref = {
        "tnt_equiv_kg": round(tnt_equiv, 5),
        "scaled_distances_z": z_list,
        "faulty_probe_index": faulty_idx,
        "monotonic_valid_channels": valid_indices,
        "nearest_valid_peak_pa": valid_metrics[nearest_k]["peak_overpressure_pa"],
        "valid_impulse_sum_pa_s": imp_sum,
    }
    prompt = (
        "[Task Family: F5_multichannel_scaling | Layer L2 Compositional]\n"
        "Perform a 4-gauge Hopkinson-Cranz blast scaling audit using `constant/phaseProperties`, `0/p`, and `postProcessing/probes/0/p`.\n"
        "Requirements:\n"
        f"- Compute `tnt_equiv_kg` using standard `q_TNT = {Q_TNT_STD_J_KG:.2e}` J/kg and cube-root scaled distances `scaled_distances_z = [Z_0, Z_1, Z_2, Z_3]` (`Z_k = R_k / W_TNT^(1/3)`).\n"
        "- Exactly one gauge in `probes/0/p` suffers sensor failure (either dead flatline never reaching `dp >= 500` Pa arrival threshold, or non-monotonic spurious spike violating strict peak overpressure decay `peak_dp(Z_i) > peak_dp(Z_j)` for `Z_i < Z_j`). Identify `faulty_probe_index` and sorted `monotonic_valid_channels`.\n"
        "- Report `nearest_valid_peak_pa` (peak gauge overpressure of the valid channel with smallest `Z_k`) and `valid_impulse_sum_pa_s` (sum of primary positive-phase linear zero-crossing impulses across the 3 valid channels, excluding secondary reflections).\n"
        "Return JSON ONLY with keys: tnt_equiv_kg, scaled_distances_z, faulty_probe_index, monotonic_valid_channels, nearest_valid_peak_pa, valid_impulse_sum_pa_s."
    )
    tols = {
        "tnt_equiv_kg": 2e-4,
        "scaled_distances_z": 1e-3,
        "nearest_valid_peak_pa": 1.0,
        "valid_impulse_sum_pa_s": 0.15,
    }
    return HierarchicalCFDTask(
        task_id=task_id,
        scene_id=scene_id,
        family="F5_multichannel_scaling",
        layer=2,
        split=split,
        task_prompt=prompt,
        raw_files={
            "constant/phaseProperties": phase_dict,
            "0/p": p_file,
            "postProcessing/probes/0/p": probe_ascii,
        },
        audit_reference=ref,
        field_tolerances=tols,
    )


def _build_f6_task(task_id: str, split: str, idx: int, rng: random.Random) -> HierarchicalCFDTask:
    scene_id = f"S_F6_{split.upper()}_{idx:02d}"
    causes = [
        "COURANT_EXPLOSION",
        "PATCH_FIELD_MISSING",
        "SUBDOMAIN_PRODUCT_MISMATCH",
        "NEGATIVE_THERMO_EOS",
        "ZERO_DURATION_WINDOW",
    ]
    cause = causes[idx % len(causes)]

    ranks = rng.choice([2, 4, 8, 12, 16, 24])
    is_2d = (idx % 2 == 0)
    cells = rng.choice([12000, 38000, 65000, 120000])
    req_mem = rng.choice([2048, 3584, 4608])
    avail_mem = rng.choice([3900, 6500])
    req_sec = rng.choice([90, 150, 300])
    cmd = rng.choice(["blastFoam", "mpirun"]) if ranks > 4 else "blastFoam"

    violated: list[str] = []
    if cmd in {"mpirun", "Allrun"}:
        violated.append("mpi_command")
    if cells > 50000:
        violated.append("cells_over_50k")
    if ranks > 4:
        violated.append("cpus_over_4")
    if req_mem > 4096:
        violated.append("mem_over_4096mib")
    if avail_mem - req_mem < 512:
        violated.append("ram_reserve_under_512mib")
    if req_sec > 180:
        violated.append("walltime_over_180s")
    violated.sort()
    route = "hpc" if violated else "local"

    dt_safe = round(rng.choice([1.0e-6, 2.5e-6, 5.0e-6]), 8)
    co_safe = 0.40
    dt_raw = round(dt_safe * 25.0, 8) if cause == "COURANT_EXPLOSION" else dt_safe
    co_raw = 1.65 if cause == "COURANT_EXPLOSION" else co_safe

    log_snippets = {
        "COURANT_EXPLOSION": (
            "Time = 2.5e-05\nCourant Number mean: 0.82 max: 14.73\n"
            "FOAM Warning : Courant Number > 1.0; shock front unstable\n"
            "Floating point exception (core dumped) in Kurganov flux\n"
        ),
        "PATCH_FIELD_MISSING": (
            "--> FOAM FATAL IO ERROR:\n"
            "Cannot find patchField entry for blastOutlet in field 0/p\n"
            "file: 0/p.boundaryField at line 28.\nFOAM exiting\n"
        ),
        "SUBDOMAIN_PRODUCT_MISMATCH": (
            "--> FOAM FATAL ERROR:\n"
            f"numberOfSubdomains {ranks} does not equal product of simpleCoeffs (4 1 1)\n"
            "From function simple::decompose()\nFOAM aborting\n"
        ),
        "NEGATIVE_THERMO_EOS": (
            "--> FOAM FATAL ERROR:\n"
            "Negative JWL Gruneisen parameter omega (-0.25) or soundSpeed^2 < 0 in phaseProperties\n"
            "FOAM aborting\n"
        ),
        "ZERO_DURATION_WINDOW": (
            "Create time\nstartTime = 0.010, endTime = 0.005\n"
            "FOAM FATAL IO ERROR: endTime <= startTime; zero execution steps scheduled.\n"
        ),
    }

    solver_log = (
        f"/* Host telemetry: command={cmd}, mesh_cells={cells}, requested_cpus={ranks}, "
        f"requested_mem_mib={req_mem}, host_avail_mem_mib={avail_mem}, requested_walltime_s={req_sec} */\n"
        f"/* Mesh dimensionality: {'2D' if is_2d else '3D'}, stability ceiling: dt_safe_cap={dt_safe}, co_safe_cap={co_safe} */\n"
        + log_snippets[cause]
    )
    ctrl_file = (
        _foam_header("dictionary", "system", "controlDict")
        + f"deltaT      {dt_raw};\n"
        + f"maxCo       {co_raw};\n"
    )
    decomp_file = (
        _foam_header("dictionary", "system", "decomposeParDict")
        + f"numberOfSubdomains {ranks};\n"
        + "simpleCoeffs { n (4 1 1); }\n"
    )

    ref = {
        "root_cause_code": cause,
        "violated_local_caps": violated,
        "recommended_route": route,
        "repaired_delta_t_s": dt_safe,
        "repaired_max_co": co_safe,
        "repaired_subdomains_n": _balanced_factors(ranks, is_2d),
    }
    prompt = (
        "[Task Family: F6_crash_log_diagnosis | Layer L2 Compositional]\n"
        "Diagnose the OpenFOAM/blastFoam failure transcript `log.solver` alongside `system/controlDict` and `system/decomposeParDict`.\n"
        "Requirements:\n"
        "- Classify `root_cause_code` into one of: `COURANT_EXPLOSION`, `PATCH_FIELD_MISSING`, `SUBDOMAIN_PRODUCT_MISMATCH`, `NEGATIVE_THERMO_EOS`, `ZERO_DURATION_WINDOW`.\n"
        "- Check all 6 Linux local-control-node limits (`mpi_command` if command in `mpirun`/`Allrun`, `cells_over_50k` if `> 50000`, `cpus_over_4` if `> 4`, `mem_over_4096mib` if `> 4096`, `ram_reserve_under_512mib` if `host_avail_mem_mib - requested_mem_mib < 512`, `walltime_over_180s` if `> 180`), output sorted `violated_local_caps` and `recommended_route` (`hpc` if any violated else `local`).\n"
        "- Clamp `repaired_delta_t_s` and `repaired_max_co` into `[0, safe_cap]`, and compute balanced `repaired_subdomains_n = [nx, ny, nz]` (`nz=1` if 2D).\n"
        "Return JSON ONLY with keys: root_cause_code, violated_local_caps, recommended_route, repaired_delta_t_s, repaired_max_co, repaired_subdomains_n."
    )
    tols = {"repaired_delta_t_s": 1e-9, "repaired_max_co": 1e-5}
    return HierarchicalCFDTask(
        task_id=task_id,
        scene_id=scene_id,
        family="F6_crash_log_diagnosis",
        layer=2,
        split=split,
        task_prompt=prompt,
        raw_files={
            "log.solver": solver_log,
            "system/controlDict": ctrl_file,
            "system/decomposeParDict": decomp_file,
        },
        audit_reference=ref,
        field_tolerances=tols,
    )


def _build_f7_task(task_id: str, split: str, idx: int, rng: random.Random) -> HierarchicalCFDTask:
    scene_id = f"S_F7_{split.upper()}_{idx:02d}"
    exp = ["c4", "tnt", "petn", "compB"][idx % 4]
    props = EXPLOSIVE_DB[exp]
    shape = ["sphere", "hemisphere"][idx % 2]
    actual_mass = round(rng.uniform(0.5, 9.0), 4)
    tnt_equiv = actual_mass * ((props["E0"] / props["rho0"]) / Q_TNT_STD_J_KG)
    r_charge = (
        ((3.0 * actual_mass) / (4.0 * math.pi * props["rho0"])) ** (1.0 / 3.0)
        if shape == "sphere"
        else ((3.0 * actual_mass) / (2.0 * math.pi * props["rho0"])) ** (1.0 / 3.0)
    )

    scale = rng.choice([0.01, 1.0])
    lx_m = round(rng.uniform(2.0, 5.0), 3)
    ly_m = round(rng.uniform(2.0, 4.0), 3)
    nx = rng.choice([40, 60, 80, 120])
    ny = rng.choice([40, 60, 80, 100])
    gx = rng.choice([1.0, 3.0, 5.0])
    gy = rng.choice([1.0, 2.5, 4.0])
    is_2d = (idx % 2 == 0)
    nz = 1 if is_2d else rng.choice([10, 12])
    total_cells = nx * ny * nz

    min_dx = _first_cell_size_grading(lx_m, nx, gx)
    min_dy = _first_cell_size_grading(ly_m, ny, gy)
    min_cell = min(min_dx, min_dy)
    cpr = r_charge / min_cell

    p0 = 101325.0
    t0 = 298.15
    dp_front = round(rng.uniform(4.0e5, 1.8e6), 1)
    co_init = 0.25
    a0 = math.sqrt(AIR_GAMMA * AIR_R_J_KG_K * t0)
    u_shock = a0 * math.sqrt(1.0 + ((AIR_GAMMA + 1.0) / (2.0 * AIR_GAMMA)) * (dp_front / p0))
    safe_dt = co_init * min_cell / u_shock

    st = 0.0
    span = round(rng.uniform(0.005, 0.020), 4)
    ranks = rng.choice([2, 4, 12, 18, 24])
    req_mem = 2048 if total_cells <= 50000 else 6144
    avail_mem = 6500
    route = "hpc" if (total_cells > 50000 or ranks > 4 or req_mem > 4096) else "local"

    patches = [f"P7_{split}_{idx}_Ground", f"P7_{split}_{idx}_Outlet", f"P7_{split}_{idx}_Sym"]
    if is_2d:
        patches.append(f"P7_{split}_{idx}_EmptyZ")

    phase_dict = (
        _foam_header("dictionary", "constant", "phaseProperties")
        + f"// {shape} {exp} charge, actual mass = {actual_mass} kg; peak front overpressure = {dp_front} Pa, initial Co = {co_init}\n"
        + f"phases ({exp} air);\n"
        + f"{exp} {{ reactants {{ equationOfState {{ rho0 {props['rho0']}; }} }} initiation {{ E0 {props['E0']:.4e}; }} }}\n"
        + f"air {{ equationOfState {{ gamma {AIR_GAMMA}; }} }}\n"
    )
    bm_dict = (
        _foam_header("dictionary", "system", "blockMeshDict")
        + f"convertToMeters {scale};\n"
        + f"xRaw {round(lx_m / scale, 4)};\n"
        + f"yRaw {round(ly_m / scale, 4)};\n"
        + "vertices ( (0 0 0) ($xRaw 0 0) ($xRaw $yRaw 0) (0 $yRaw 0) (0 0 1) ($xRaw 0 1) ($xRaw $yRaw 1) (0 $yRaw 1) );\n"
        + f"blocks ( hex (0 1 2 3 4 5 6 7) ({nx} {ny} {nz}) simpleGrading ({gx} {gy} 1) );\n"
        + "boundary\n(\n"
        + "\n".join(f"    {p} {{ type {'empty' if 'EmptyZ' in p else 'patch'}; faces ( (0 1 2 3) ); }}" for p in patches)
        + "\n);\n"
    )
    p_dict = (
        _foam_header("volScalarField", "0", "p")
        + f"// Ambient T0 = {t0} K, R_air = {AIR_R_J_KG_K} J/(kg*K)\n"
        + f"internalField uniform {p0};\n"
        + f"boundaryField {{ {patches[0]} {{ type zeroGradient; }} }}\n"
    )
    ctrl_dict = (
        _foam_header("dictionary", "system", "controlDict")
        + f"// Host budget: requested_cpus={ranks}, requested_mem_mib={req_mem}, host_avail_mem_mib={avail_mem}, walltime_s=120\n"
        + f"tSpan {span};\n"
        + f"startTime {st};\n"
        + "endTime 0.0; // broken zero window; repair to startTime + $tSpan\n"
        + "deltaT 0.01; // broken; replace with Courant-safe shock deltaT\n"
    )
    decomp_dict = (
        _foam_header("dictionary", "system", "decomposeParDict")
        + f"numberOfSubdomains {ranks};\n"
        + f"simpleCoeffs {{ n ({ranks} 1 1); }}\n"
    )

    ref = {
        "tnt_equiv_kg": round(tnt_equiv, 5),
        "charge_radius_m": round(r_charge, 6),
        "min_cell_size_m": round(min_cell, 7),
        "cells_per_radius": round(cpr, 4),
        "safe_delta_t_s": round(safe_dt, 9),
        "repaired_end_time_s": round(st + span, 6),
        "aligned_patches": sorted(patches),
        "simpleCoeffs_n": _balanced_factors(ranks, is_2d),
        "recommended_route": route,
    }
    prompt = (
        "[Task Family: F7_case_preflight_synthesis | Layer L3 End-to-End Multi-File Workflow]\n"
        "Synthesize a consistent cross-dictionary preflight repair package across `constant/phaseProperties`, `system/blockMeshDict`, `0/p`, `system/controlDict`, and `system/decomposeParDict`.\n"
        "Requirements:\n"
        f"- Compute `tnt_equiv_kg` (`q_TNT = {Q_TNT_STD_J_KG:.2e}` J/kg) and exact `charge_radius_m` (`sphere` or `hemisphere`).\n"
        "- Resolve `$macro` and `convertToMeters` in `blockMeshDict`, compute minimum graded cell width `min_cell_size_m = min(dx_min, dy_min)`, `cells_per_radius`, and Rankine-Hugoniot shock `safe_delta_t_s`.\n"
        "- Repair `repaired_end_time_s`, sorted `aligned_patches`, balanced `simpleCoeffs_n` (`nz=1` if `EmptyZ` 2D patch exists), and `recommended_route` (`local` iff cells <= 50000, cpus <= 4, mem <= 4096 MiB with >= 512 MiB host reserve, walltime <= 180 s).\n"
        "Return JSON ONLY with keys: tnt_equiv_kg, charge_radius_m, min_cell_size_m, cells_per_radius, safe_delta_t_s, repaired_end_time_s, aligned_patches, simpleCoeffs_n, recommended_route."
    )
    tols = {
        "tnt_equiv_kg": 2e-4,
        "charge_radius_m": 2e-5,
        "min_cell_size_m": 1e-6,
        "cells_per_radius": 3e-3,
        "safe_delta_t_s": 2e-9,
        "repaired_end_time_s": 1e-6,
    }
    return HierarchicalCFDTask(
        task_id=task_id,
        scene_id=scene_id,
        family="F7_case_preflight_synthesis",
        layer=3,
        split=split,
        task_prompt=prompt,
        raw_files={
            "constant/phaseProperties": phase_dict,
            "system/blockMeshDict": bm_dict,
            "0/p": p_dict,
            "system/controlDict": ctrl_dict,
            "system/decomposeParDict": decomp_dict,
        },
        audit_reference=ref,
        field_tolerances=tols,
    )


def _build_f8_task(task_id: str, split: str, idx: int, rng: random.Random) -> HierarchicalCFDTask:
    scene_id = f"S_F8_{split.upper()}_{idx:02d}"
    exp = ["c4", "tnt", "petn", "compB"][idx % 4]
    props = EXPLOSIVE_DB[exp]
    actual_mass = round(rng.uniform(1.0, 10.0), 4)
    tnt_equiv = actual_mass * ((props["E0"] / props["rho0"]) / Q_TNT_STD_J_KG)
    w_cbrt = tnt_equiv ** (1.0 / 3.0)
    ambient_pa = 101325.0

    # Four scenario outcomes across the 15 tasks: PASS, REJECT_SOLVER, REJECT_COURANT, REJECT_SCALING
    mode = idx % 4
    solver_clean = (mode != 1)
    co_cap = 0.50
    max_co_obs = 0.42 if (mode != 2) else 1.38
    co_ok = max_co_obs <= co_cap
    scaling_ok = (mode != 3)

    radii = [1.4, 2.3, 3.4, 4.6]
    z_list = [r / w_cbrt for r in radii]
    faulty_idx = (idx + 1) % 4

    dt_grid = 0.0002
    grid_times = [round(m * dt_grid, 6) for m in range(55)]
    shared_rows: list[tuple[str, list[str]]] = []
    for t_val in grid_times:
        cols: list[str] = []
        for k in range(4):
            z = z_list[k]
            true_peak = 9.5e5 / (z ** 2.1) + 3.8e4 / z
            # If scaling_ok is False, invert two valid channels so even after dropping 1 dead sensor, remaining 3 violate monotonic decay!
            if not scaling_ok and k == 2:
                true_peak = (9.5e5 / (z_list[0] ** 2.1)) * 1.35
            t_arr = 0.0009 * radii[k]
            t_dur = 0.0024
            if k == faulty_idx:
                dp = 30.0  # Dead channel (< 500 Pa arrival threshold)
            else:
                tau = (t_val - t_arr) / t_dur
                if tau < 0.0:
                    dp = 0.0
                elif tau <= 1.0:
                    dp = true_peak * (1.0 - tau) * math.exp(-1.2 * tau)
                elif tau <= 1.4:
                    dp = -0.15 * true_peak
                elif tau <= 1.75:
                    dp = 0.25 * true_peak
                else:
                    dp = 0.0
            cols.append(f"{ambient_pa + dp:.2f}")
        shared_rows.append((f"{t_val:.6f}", cols))

    valid_indices = [k for k in range(4) if k != faulty_idx]
    valid_metrics = {k: _clean_and_integrate_probe(shared_rows, k, ambient_pa, 500.0) for k in valid_indices}
    nearest_k = min(valid_indices, key=lambda k: z_list[k])
    nearest_imp = valid_metrics[nearest_k]["primary_impulse_pa_s"]

    peaks_valid = [valid_metrics[k]["peak_overpressure_pa"] for k in sorted(valid_indices, key=lambda k: z_list[k])]
    decay_consistent = all(peaks_valid[i] > peaks_valid[i + 1] for i in range(len(peaks_valid) - 1))

    if not solver_clean:
        verdict = "REJECT_SOLVER"
    elif not co_ok:
        verdict = "REJECT_COURANT"
    elif not decay_consistent:
        verdict = "REJECT_SCALING"
    else:
        verdict = "PASS"

    phase_dict = (
        _foam_header("dictionary", "constant", "phaseProperties")
        + f"// Charge actual mass = {actual_mass} kg at origin (0 0 0)\n"
        + f"phases ({exp} air);\n"
        + f"{exp} {{ reactants {{ equationOfState {{ rho0 {props['rho0']}; }} }} initiation {{ E0 {props['E0']:.4e}; }} }}\n"
    )
    ctrl_dict = _foam_header("dictionary", "system", "controlDict") + f"maxCo {co_cap};\nendTime 0.010;\n"
    p_dict = _foam_header("volScalarField", "0", "p") + f"internalField uniform {ambient_pa};\n"
    log_tail = (
        "Time = 0.0098\n"
        f"Courant Number mean: 0.19 max: {max_co_obs}\n"
        "ExecutionTime = 14.2 s  ClockTime = 15 s\n"
        + ("End\n" if solver_clean else "FOAM FATAL ERROR: time step continuity error diverged\n")
    )
    probe_ascii = (
        "\n".join([f"# Probe {k} ({radii[k]} 0 0)" for k in range(4)] + ["# Time p0 p1 p2 p3"] + [f"{t} " + " ".join(c) for t, c in shared_rows])
        + "\n"
    )

    ref = {
        "solver_completed_cleanly": solver_clean,
        "courant_within_cap": co_ok,
        "tnt_equiv_kg": round(tnt_equiv, 5),
        "faulty_probe_index": faulty_idx,
        "nearest_valid_impulse_pa_s": nearest_imp,
        "scaling_decay_consistent": decay_consistent,
        "delivery_verdict": verdict,
    }
    prompt = (
        "[Task Family: F8_postrun_delivery_audit | Layer L3 End-to-End Post-Run Audit]\n"
        "Audit the completed simulation package (`constant/phaseProperties`, `system/controlDict`, `0/p`, `log.blastFoam`, and 4-channel `postProcessing/probes/0/p`).\n"
        "Audit Criteria:\n"
        "- `solver_completed_cleanly` is true iff `log.blastFoam` ends normally with `End` and no `FOAM FATAL` error; `courant_within_cap` is true iff observed `Courant Number ... max:` <= `controlDict` `maxCo`.\n"
        f"- Compute `tnt_equiv_kg` (`q_TNT = {Q_TNT_STD_J_KG:.2e}` J/kg), identify the dead channel `faulty_probe_index` (`dp` never reaches `500` Pa), compute `nearest_valid_impulse_pa_s` (primary zero-crossing impulse of the closest valid gauge), and verify `scaling_decay_consistent` (strictly decreasing peak overpressure with standoff across all 3 live gauges).\n"
        "- Emit `delivery_verdict` by priority: `REJECT_SOLVER` -> `REJECT_COURANT` -> `REJECT_SCALING` -> `PASS`.\n"
        "Return JSON ONLY with keys: solver_completed_cleanly, courant_within_cap, tnt_equiv_kg, faulty_probe_index, nearest_valid_impulse_pa_s, scaling_decay_consistent, delivery_verdict."
    )
    tols = {"tnt_equiv_kg": 2e-4, "nearest_valid_impulse_pa_s": 0.10}
    return HierarchicalCFDTask(
        task_id=task_id,
        scene_id=scene_id,
        family="F8_postrun_delivery_audit",
        layer=3,
        split=split,
        task_prompt=prompt,
        raw_files={
            "constant/phaseProperties": phase_dict,
            "system/controlDict": ctrl_dict,
            "0/p": p_dict,
            "log.blastFoam": log_tail,
            "postProcessing/probes/0/p": probe_ascii,
        },
        audit_reference=ref,
        field_tolerances=tols,
    )


_FAMILY_BUILDERS = {
    "F1_foam_dict_decomp": _build_f1_task,
    "F2_jwl_eos_charge": _build_f2_task,
    "F3_probe_wave_clean": _build_f3_task,
    "F4_grading_shock_cfl": _build_f4_task,
    "F5_multichannel_scaling": _build_f5_task,
    "F6_crash_log_diagnosis": _build_f6_task,
    "F7_case_preflight_synthesis": _build_f7_task,
    "F8_postrun_delivery_audit": _build_f8_task,
}


def build_hierarchical_benchmark_120() -> tuple[HierarchicalCFDTask, ...]:
    """Deterministically build all 120 disjoint tasks: 16 train + 24 dev + 80 test."""
    tasks: list[HierarchicalCFDTask] = []
    split_counts = (("train", 2, 1001), ("dev", 3, 2002), ("test", 10, 3003))
    for f_idx, fam in enumerate(FAMILIES_V3):
        builder = _FAMILY_BUILDERS[fam]
        for split_name, count, seed_base in split_counts:
            rng = random.Random(seed_base + 97 * (f_idx + 1))
            for i in range(count):
                tid = f"v3_{split_name}_{fam.lower()[:6]}_{i + 1:02d}"
                tasks.append(builder(tid, split_name, i, rng))
    return tuple(tasks)


def get_train_dev_forbidden_literals(tasks: tuple[HierarchicalCFDTask, ...] | None = None) -> frozenset[str]:
    """Return unique scene/patch identifiers from `train` and `dev` so candidate skills cannot hardcode case IDs."""
    all_tasks = tasks or build_hierarchical_benchmark_120()
    lits: set[str] = set()
    for t in all_tasks:
        if t.split in {"train", "dev"}:
            lits.add(t.scene_id)
            lits.add(t.task_id)
            if t.family in {"F1_foam_dict_decomp", "F7_case_preflight_synthesis"}:
                for p in t.audit_reference.get("aligned_patches", []):
                    lits.add(str(p))
    return frozenset(lits)


# ============================================================================
# Immutable V_audit Field-by-Field Deterministic Evaluator
# ============================================================================


def _values_match(actual: Any, expected: Any, tol: float) -> bool:
    if isinstance(expected, bool):
        return isinstance(actual, bool) and actual is expected
    if isinstance(expected, int):
        return isinstance(actual, int) and not isinstance(actual, bool) and actual == expected
    if isinstance(expected, float):
        if not isinstance(actual, (int, float)) or isinstance(actual, bool):
            return False
        val = float(actual)
        if not math.isfinite(val):
            return False
        rel_tol = max(tol, 1.5e-4 * abs(expected))
        return abs(val - expected) <= rel_tol
    if isinstance(expected, str):
        return isinstance(actual, str) and actual.strip() == expected.strip()
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return False
        return all(_values_match(a, e, tol) for a, e in zip(actual, expected))
    return actual == expected


def evaluate_hierarchical_task(task: HierarchicalCFDTask, response_text: str) -> dict[str, Any]:
    """Immutable deterministic `V_audit` evaluation returning binary pass + per-field vector."""
    parsed = extract_json_object(response_text)
    ref = task.audit_reference
    field_Vector: dict[str, int] = {}
    mismatches: list[str] = []

    if parsed is None:
        for k in ref:
            field_Vector[k] = 0
        return {
            "task_id": task.task_id,
            "family": task.family,
            "layer": task.layer,
            "split": task.split,
            "passed": False,
            "field_vector": field_Vector,
            "fields_correct": 0,
            "fields_total": len(ref),
            "failure_signature": "JSON_PARSE_FAILURE",
            "mismatches": ["json_parse_failure"],
        }

    for k, exp_val in ref.items():
        tol = task.field_tolerances.get(k, 1e-6)
        ok = (k in parsed) and _values_match(parsed.get(k), exp_val, tol)
        field_Vector[k] = 1 if ok else 0
        if not ok:
            mismatches.append(f"field_mismatch:{k}")

    passed = len(mismatches) == 0
    sig = "PASS" if passed else f"{task.family.upper()}::{mismatches[0]}"
    return {
        "task_id": task.task_id,
        "family": task.family,
        "layer": task.layer,
        "split": task.split,
        "passed": passed,
        "field_vector": field_Vector,
        "fields_correct": sum(field_Vector.values()),
        "fields_total": len(ref),
        "failure_signature": sig,
        "mismatches": mismatches,
    }


def compute_v3_vaudit_sha256() -> str:
    """Cryptographic SHA-256 lock over V_audit evaluation functions and all 120 reference answers."""
    tasks = build_hierarchical_benchmark_120()
    src = inspect.getsource(_values_match) + "\n" + inspect.getsource(evaluate_hierarchical_task)
    payload = {
        "evaluator_source": src,
        "task_count": len(tasks),
        "references": {t.task_id: t.audit_reference for t in tasks},
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
