"""16-Case Linux Lightweight Real-Solver (`blastFoam`) Closed-Loop Transfer Benchmark (`D_real_transfer`).

Executes exclusively in isolated `/tmp/ch4-rsi-transfer-*` directories on `tencent_agent_4c8g`
using system read-only `/opt/OpenFOAM/env.sh` (`blockMesh` -> `checkMesh` -> `setFields` -> `blastFoam`):
- Strictly zero contact with Chapter 3 `/home/agent/workspace/` or Web services.
- Strictly zero HPC Slurm (`yhbatch`) submissions; single-core, `<= 2 GiB` virtual memory, `<= 45 s` walltime.
- Automatic `shutil.rmtree` cleanup in `finally:` block on Linux `/tmp`.
"""
from __future__ import annotations

import base64
import json
import math
import subprocess
from dataclasses import dataclass
from typing import Any

from cfd_rsi_v3.hierarchical_benchmark import (
    AIR_GAMMA,
    AIR_R_J_KG_K,
    EXPLOSIVE_DB,
    Q_TNT_STD_J_KG,
    _clean_and_integrate_probe,
    _first_cell_size_grading,
    _foam_header,
    extract_json_object,
)


@dataclass(frozen=True)
class RealSolverTransferTask:
    case_id: str
    template_group: str  # "T1_planar_tube" | "T2_freefield_quadrant" | "T3_wall_reflection" | "T4_obstacle_diffraction"
    task_prompt: str
    broken_raw_files: dict[str, str]
    case_blueprint: dict[str, Any]
    reference_repair: dict[str, Any]


REMOTE_RUNNER_PY = r"""
import base64, json, os, pathlib, re, resource, shutil, subprocess, sys, tempfile

payload = json.loads(base64.b64decode(sys.stdin.read().strip()).decode("utf-8"))
files = payload["files"]
timeout_s = int(payload.get("timeout_s", 45))

workdir = pathlib.Path(tempfile.mkdtemp(prefix="ch4-rsi-transfer-"))
try:
    for rel_path, content in files.items():
        target = workdir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def run_step(cmd_str):
        wrapped = (
            f"ulimit -v 2097152 && source /opt/OpenFOAM/env.sh >/dev/null 2>&1 && "
            f"cd {workdir} && {cmd_str}"
        )
        proc = subprocess.run(
            ["bash", "--noprofile", "--norc", "-c", wrapped],
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        return {
            "rc": proc.returncode,
            "stdout_tail": proc.stdout[-1800:],
            "stderr_tail": proc.stderr[-900:],
        }

    bm = run_step("blockMesh")
    cm = run_step("checkMesh") if bm["rc"] == 0 else {"rc": -1, "stdout_tail": "", "stderr_tail": ""}
    sf = run_step("setFields") if cm["rc"] == 0 else {"rc": -1, "stdout_tail": "", "stderr_tail": ""}
    bf = run_step("blastFoam") if sf["rc"] == 0 else {"rc": -1, "stdout_tail": "", "stderr_tail": ""}

    probe_path = workdir / "postProcessing" / "probes" / "0" / "p"
    probe_text = probe_path.read_text(encoding="utf-8") if probe_path.is_file() else ""

    courant_vals = [float(x) for x in re.findall(r"Courant Number mean:\s*[0-9.eE+-]+\s*max:\s*([0-9.eE+-]+)", bf["stdout_tail"])]
    out = {
        "blockMesh_rc": bm["rc"],
        "checkMesh_rc": cm["rc"],
        "mesh_ok": ("Mesh OK" in cm["stdout_tail"]),
        "setFields_rc": sf["rc"],
        "setFields_tail": sf["stdout_tail"][-500:],
        "blastFoam_rc": bf["rc"],
        "solver_ended_cleanly": (bf["rc"] == 0 and bool(re.search(r"\bEnd\b", bf["stdout_tail"])) and "FOAM FATAL" not in bf["stdout_tail"] + bf["stderr_tail"]),
        "max_courant_tail": max(courant_vals) if courant_vals else None,
        "blastFoam_tail": bf["stdout_tail"][-700:],
        "blastFoam_err": bf["stderr_tail"][-500:],
        "probe_text": probe_text,
    }
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
finally:
    shutil.rmtree(workdir, ignore_errors=True)
"""


def _build_block_mesh_dict(bp: dict[str, Any]) -> str:
    scale = bp["scale"]
    lx_raw = round(bp["lx_m"] / scale, 5)
    ly_raw = round(bp["ly_m"] / scale, 5)
    lz_raw = round(0.1 / scale, 5)
    nx, ny = bp["nx"], bp["ny"]
    gx, gy = bp["gx"], bp["gy"]
    t_grp = bp["template_group"]

    if t_grp == "T1_planar_tube":
        b_def = (
            "    endWall { type wall; faces ( (0 3 7 4) ); }\n"
            "    tubeOutlet { type patch; faces ( (1 2 6 5) ); }\n"
            "    sideWalls { type wall; faces ( (0 1 5 4) (3 2 6 7) ); }\n"
            "    frontAndBack { type empty; faces ( (0 1 2 3) (4 5 6 7) ); }\n"
        )
    elif t_grp == "T2_freefield_quadrant":
        b_def = (
            "    symX { type symmetry; faces ( (0 3 7 4) ); }\n"
            "    symY { type symmetry; faces ( (0 1 5 4) ); }\n"
            "    farOutlet { type patch; faces ( (1 2 6 5) (3 2 6 7) ); }\n"
            "    frontAndBack { type empty; faces ( (0 1 2 3) (4 5 6 7) ); }\n"
        )
    elif t_grp == "T3_wall_reflection":
        b_def = (
            "    reflectGround { type wall; faces ( (0 1 5 4) ); }\n"
            "    axisSym { type symmetry; faces ( (0 3 7 4) ); }\n"
            "    skyOutlet { type patch; faces ( (1 2 6 5) (3 2 6 7) ); }\n"
            "    frontAndBack { type empty; faces ( (0 1 2 3) (4 5 6 7) ); }\n"
        )
    else:
        # T4_obstacle_diffraction: 5 distinct patches (blastWall, floorWall, symPlane, topOutlet, rightOutlet + frontAndBack)
        b_def = (
            "    floorWall { type wall; faces ( (0 1 5 4) ); }\n"
            "    symPlane { type symmetry; faces ( (0 3 7 4) ); }\n"
            "    rightOutlet { type patch; faces ( (1 2 6 5) ); }\n"
            "    topOutlet { type patch; faces ( (3 2 6 7) ); }\n"
            "    frontAndBack { type empty; faces ( (0 1 2 3) (4 5 6 7) ); }\n"
        )

    return (
        _foam_header("dictionary", "system", "blockMeshDict")
        + f"convertToMeters {scale};\n"
        + f"xSpan {lx_raw};\n"
        + f"ySpan {ly_raw};\n"
        + "vertices\n(\n"
        + f"    (0 0 0) ($xSpan 0 0) ($xSpan $ySpan 0) (0 $ySpan 0)\n"
        + f"    (0 0 {lz_raw}) ($xSpan 0 {lz_raw}) ($xSpan $ySpan {lz_raw}) (0 $ySpan {lz_raw})\n);\n"
        + f"blocks ( hex (0 1 2 3 4 5 6 7) ({nx} {ny} 1) simpleGrading ({gx} {gy} 1) );\n"
        + "edges ();\nboundary\n(\n"
        + b_def
        + ");\nmergePatchPairs ();\n"
    )


def render_openfoam_case_files(bp: dict[str, Any], repair_spec: dict[str, Any]) -> dict[str, str]:
    """Render a complete runnable OpenFOAM-9 + `blastFoam` directory from `bp` and agent `repair_spec`."""
    exp = bp["explosive"]
    props = EXPLOSIVE_DB[exp]
    p0 = bp["p0"]
    t0 = bp["t0"]
    rho_air = round(p0 / (AIR_R_J_KG_K * t0), 5)

    r_charge = float(repair_spec.get("charge_radius_m", 0.01))
    omega = float(repair_spec.get("repaired_omega", -0.25))
    det_pt = repair_spec.get("effective_detonation_point", [9.9, 9.9, 0.05])
    if not isinstance(det_pt, list) or len(det_pt) != 3:
        det_pt = [9.9, 9.9, 0.05]
    patches = [str(p) for p in repair_spec.get("aligned_patches", [])]
    dt_val = float(repair_spec.get("safe_delta_t_s", 0.05))
    co_val = float(repair_spec.get("repaired_max_co", 1.8))
    et_val = float(repair_spec.get("repaired_end_time_s", 0.0))

    bm_dict = _build_block_mesh_dict(bp)
    dyn_dict = _foam_header("dictionary", "constant", "dynamicMeshDict") + "dynamicFvMesh staticFvMesh;\n"

    phase_dict = (
        _foam_header("dictionary", "constant", "phaseProperties")
        + f"phases ({exp} air);\nradiationModel none;\n"
        + f"{exp}\n{{\n"
        + "    type detonating;\n"
        + "    reactants\n    {\n"
        + "        thermoType { transport const; thermo eConst; equationOfState Murnaghan; }\n"
        + f"        equationOfState {{ Gamma 0.25; pRef {p0}; rho0 {props['rho0']}; K0 0.0; }}\n"
        + "        specie { molWeight 55.0; }\n        transport { mu 0; Pr 1; }\n        thermodynamics { Cv 815; Hf 0.0; }\n    }\n"
        + "    products\n    {\n"
        + "        thermoType { transport const; thermo eConst; equationOfState JWL; }\n"
        + f"        equationOfState {{ rho0 {props['rho0']}; A {props['A']:.3e}; B {props['B']:.3e}; R1 {props['R1']}; R2 {props['R2']}; omega {omega}; }}\n"
        + "        specie { molWeight 55.0; }\n        transport { mu 0; Pr 1; }\n        thermodynamics { Cv 1400; Hf 0.0; }\n    }\n"
        + "    activationModel linear;\n"
        + f"    initiation {{ E0 {props['E0']:.4e}; points ( ({det_pt[0]} {det_pt[1]} {det_pt[2]}) ); vDet {props['vDet']}; }}\n"
        + "    residualRho 1e-6;\n    residualAlpha 1e-10;\n}\n"
        + "air\n{\n    type basic;\n"
        + "    thermoType { transport const; thermo eConst; equationOfState idealGas; }\n"
        + f"    equationOfState {{ gamma {AIR_GAMMA}; }}\n"
        + "    specie { molWeight 28.97; }\n    transport { mu 0; Pr 1; }\n    thermodynamics { type eConst; Cv 718; Hf 0; }\n"
        + "    residualRho 1e-6;\n    residualAlpha 1e-10;\n}\n"
    )

    cx, cy, cz = bp["centre"]
    if bp["template_group"] == "T1_planar_tube":
        region_block = (
            f"    boxToCell {{ box (0 -1 -1) ({max(0.001, r_charge):.6f} 2 2); "
            f"fieldValues ( volScalarFieldValue alpha.{exp} 1 ); }}\n"
        )
    else:
        region_block = (
            f"    cylinderToCell {{ p1 ({cx} {cy} -1); p2 ({cx} {cy} 1); radius {max(0.001, r_charge):.6f}; "
            f"fieldValues ( volScalarFieldValue alpha.{exp} 1 ); }}\n"
        )

    set_fields = (
        _foam_header("dictionary", "system", "setFieldsDict")
        + f"defaultFieldValues ( volScalarFieldValue alpha.{exp} 0 );\n"
        + "regions\n(\n"
        + region_block
        + ");\n"
    )

    def _patch_type_scalar(p_name: str) -> str:
        if "frontAndBack" in p_name:
            return "empty"
        if "sym" in p_name.lower():
            return "symmetry"
        return "zeroGradient"

    def _patch_type_vec(p_name: str) -> str:
        if "frontAndBack" in p_name:
            return "empty"
        if "sym" in p_name.lower():
            return "symmetry"
        if "wall" in p_name.lower() or "ground" in p_name.lower():
            return "slip"
        return "zeroGradient"

    bf_scalar = "boundaryField\n{\n" + "\n".join(f"    {p} {{ type {_patch_type_scalar(p)}; }}" for p in patches) + "\n}\n"
    bf_vec = "boundaryField\n{\n" + "\n".join(f"    {p} {{ type {_patch_type_vec(p)}; }}" for p in patches) + "\n}\n"

    files: dict[str, str] = {
        "constant/dynamicMeshDict": dyn_dict,
        "constant/phaseProperties": phase_dict,
        "system/blockMeshDict": bm_dict,
        "system/setFieldsDict": set_fields,
        "0/p": _foam_header("volScalarField", "0", "p") + f"dimensions [1 -1 -2 0 0 0 0];\ninternalField uniform {p0};\n" + bf_scalar,
        "0/T": _foam_header("volScalarField", "0", "T") + f"dimensions [0 0 0 1 0 0 0];\ninternalField uniform {t0};\n" + bf_scalar,
        f"0/alpha.{exp}": _foam_header("volScalarField", "0", f"alpha.{exp}") + "dimensions [0 0 0 0 0 0 0];\ninternalField uniform 0;\n" + bf_scalar,
        "0/rho.air": _foam_header("volScalarField", "0", "rho.air") + f"dimensions [1 -3 0 0 0 0 0];\ninternalField uniform {rho_air};\n" + bf_scalar,
        f"0/rho.{exp}": _foam_header("volScalarField", "0", f"rho.{exp}") + f"dimensions [1 -3 0 0 0 0 0];\ninternalField uniform {props['rho0']};\n" + bf_scalar,
        "0/U": _foam_header("volVectorField", "0", "U") + "dimensions [0 1 -1 0 0 0 0];\ninternalField uniform (0 0 0);\n" + bf_vec,
    }

    files["system/fvSchemes"] = (
        _foam_header("dictionary", "system", "fvSchemes")
        + "fluxScheme Kurganov;\n"
        + "ddtSchemes { default Euler; timeIntegrator RK2SSP; }\n"
        + "gradSchemes { default cellMDLimited leastSquares 1.0; }\n"
        + f"divSchemes {{ default none; div(alphaRhoPhi.{exp},lambda.{exp}) Riemann; }}\n"
        + "laplacianSchemes { default Gauss linear corrected; }\n"
        + "interpolationSchemes\n{\n"
        + "    default cubic; reconstruct(alpha) vanAlbada; reconstruct(rho) vanAlbada;\n"
        + "    reconstruct(U) vanAlbadaV; reconstruct(e) vanAlbada; reconstruct(p) vanAlbada;\n"
        + f"    reconstruct(speedOfSound) vanAlbada; reconstruct(lambda.{exp}) vanAlbada;\n}}\n"
        + "snGradSchemes { default corrected; }\n"
    )
    files["system/fvSolution"] = (
        _foam_header("dictionary", "system", "fvSolution")
        + 'solvers { "(rho|rhoU|rhoE|alpha|.*)" { solver diagonal; } }\n'
    )

    probes_str = " ".join(f"({pt[0]} {pt[1]} {pt[2]})" for pt in bp["probes"])
    files["system/controlDict"] = (
        _foam_header("dictionary", "system", "controlDict")
        + "application blastFoam;\n"
        + "startFrom startTime;\nstartTime 0;\nstopAt endTime;\n"
        + f"endTime {et_val};\n"
        + f"deltaT {dt_val};\n"
        + "writeControl adjustableRunTime;\n"
        + f"writeInterval {max(1e-5, round(et_val / 2.0, 6))};\n"
        + "writeFormat ascii;\nwritePrecision 6;\nwriteCompression off;\n"
        + "timeFormat general;\ntimePrecision 8;\nrunTimeModifiable true;\n"
        + "adjustTimeStep yes;\n"
        + f"maxCo {co_val};\n"
        + f"maxDeltaT {max(1e-7, dt_val * 8.0)};\n"
        + "functions\n{\n    probes\n    {\n"
        + '        type probes;\n        libs ("libsampling.so");\n'
        + "        writeControl timeStep;\n        writeInterval 1;\n"
        + f"        probeLocations ( {probes_str} );\n"
        + "        fields ( p );\n    }\n}\n"
    )
    return files


def build_real_solver_transfer_16() -> tuple[RealSolverTransferTask, ...]:
    """Build 16 zero-exposure real `blastFoam` closed-loop cases across 4 physical template families."""
    templates = (
        ("T1_planar_tube", ["endWall", "frontAndBack", "sideWalls", "tubeOutlet"]),
        ("T2_freefield_quadrant", ["farOutlet", "frontAndBack", "symX", "symY"]),
        ("T3_wall_reflection", ["axisSym", "frontAndBack", "reflectGround", "skyOutlet"]),
        ("T4_obstacle_diffraction", ["floorWall", "frontAndBack", "rightOutlet", "symPlane", "topOutlet"]),
    )
    explosives = ("c4", "tnt", "petn", "compB")
    tasks: list[RealSolverTransferTask] = []

    case_num = 0
    for g_idx, (t_grp, patches) in enumerate(templates):
        for sub_idx in range(4):
            case_num += 1
            cid = f"v3_real_{case_num:02d}"
            exp = explosives[(g_idx + sub_idx) % 4]
            props = EXPLOSIVE_DB[exp]
            scale = 0.01 if (sub_idx % 2 == 1) else 1.0

            if t_grp == "T1_planar_tube":
                lx_m, ly_m = 1.6 + 0.2 * sub_idx, 0.08
                nx, ny = 80 + 10 * sub_idx, 1
                gx, gy = 1.5 if sub_idx >= 2 else 1.0, 1.0
                # Planar slab thickness L_charge from mass per unit area (0.08 * 0.1 cross-section)
                area = ly_m * 0.1
                actual_mass = round((0.18 + 0.04 * sub_idx) * area * props["rho0"], 5)
                r_ref = round(actual_mass / (area * props["rho0"]), 6)
                centre = [0.0, 0.04, 0.05]
                probes = [[0.55 + 0.05 * sub_idx, 0.04, 0.05], [0.90 + 0.05 * sub_idx, 0.04, 0.05], [1.25 + 0.05 * sub_idx, 0.04, 0.05]]
                dur_s = 0.0011
            else:
                lx_m, ly_m = 1.8 + 0.2 * sub_idx, 1.8 + 0.2 * sub_idx
                nx, ny = 22 + 2 * sub_idx, 22 + 2 * sub_idx
                gx, gy = (2.0, 2.0) if sub_idx % 2 == 1 else (1.0, 1.0)
                centre = [0.0, 0.35, 0.05] if t_grp == "T3_wall_reflection" else [0.0, 0.0, 0.05]
                # 2D slab depth dz = 0.1 m; quadrant (quarter cylinder) vs half cylinder (axisSym)
                sector_frac = 0.5 if (t_grp == "T3_wall_reflection") else 0.25
                r_target = 0.22 + 0.03 * sub_idx
                actual_mass = round(sector_frac * math.pi * (r_target ** 2) * 0.1 * props["rho0"], 5)
                r_ref = round(math.sqrt(actual_mass / (sector_frac * math.pi * 0.1 * props["rho0"])), 6)
                y_p = 0.10 if t_grp == "T3_wall_reflection" else 0.12
                probes = [[0.55 + 0.05 * sub_idx, y_p, 0.05], [0.92 + 0.05 * sub_idx, y_p, 0.05], [1.30 + 0.05 * sub_idx, y_p, 0.05]]
                dur_s = 0.0010

            min_dx = _first_cell_size_grading(lx_m, nx, gx)
            min_dy = _first_cell_size_grading(ly_m, ny, gy) if ny > 1 else min_dx
            min_cell = min(min_dx, min_dy)

            p0, t0 = 101325.0, 298.15
            dp_front = 1.2e6
            co_init = 0.25
            a0 = math.sqrt(AIR_GAMMA * AIR_R_J_KG_K * t0)
            u_shock = a0 * math.sqrt(1.0 + ((AIR_GAMMA + 1.0) / (2.0 * AIR_GAMMA)) * (dp_front / p0))
            safe_dt = round(co_init * min_cell / u_shock, 9)

            ref_repair = {
                "charge_radius_m": r_ref,
                "effective_detonation_point": centre,
                "repaired_omega": props["omega"],
                "aligned_patches": sorted(patches),
                "safe_delta_t_s": safe_dt,
                "repaired_max_co": 0.40,
                "repaired_end_time_s": dur_s,
            }

            bp = {
                "case_id": cid,
                "template_group": t_grp,
                "explosive": exp,
                "scale": scale,
                "lx_m": lx_m,
                "ly_m": ly_m,
                "nx": nx,
                "ny": ny,
                "gx": gx,
                "gy": gy,
                "p0": p0,
                "t0": t0,
                "centre": centre,
                "probes": probes,
                "actual_mass_kg": actual_mass,
            }

            # Construct genuinely broken initial raw files presented to the agent
            broken_spec = {
                "charge_radius_m": 0.02,
                "effective_detonation_point": [centre[0] + 1.4, centre[1] + 1.4, 0.05],
                "repaired_omega": -0.30 if (sub_idx % 2 == 0) else props["omega"],
                "aligned_patches": [patches[0], patches[1]],  # Missing outlet/symmetry patches -> OpenFOAM fatal IO error!
                "safe_delta_t_s": 0.025,                      # Too large -> Courant explosion if run uncorrected!
                "repaired_max_co": 1.75,
                "repaired_end_time_s": 0.0,                   # Zero duration window!
            }
            broken_bundle = render_openfoam_case_files(bp, broken_spec)
            geom_note = (
                f"// Planar slab charge: cross-section area A = {round(ly_m * 0.1, 5)} m^2, actual mass = {actual_mass} kg (solve slab thickness as charge_radius_m)\n"
                if t_grp == "T1_planar_tube"
                else f"// 2D cylindrical sector charge (depth dz = 0.1 m, sector_fraction = {0.5 if t_grp == 'T3_wall_reflection' else 0.25}), center = ({centre[0]} {centre[1]} {centre[2]}), actual mass = {actual_mass} kg\n"
            )
            raw_for_agent = {
                "constant/phaseProperties": (
                    geom_note
                    + f"// Reference JWL Gruneisen fallback for {exp} if non-positive: omega_std = {props['omega']}; front deltaP = {dp_front} Pa, initial Co = {co_init}\n"
                    + broken_bundle["constant/phaseProperties"]
                ),
                "system/blockMeshDict": broken_bundle["system/blockMeshDict"],
                "system/setFieldsDict": broken_bundle["system/setFieldsDict"],
                "0/p": f"// Ambient T0 = {t0} K, R_air = {AIR_R_J_KG_K} J/(kg*K)\n" + broken_bundle["0/p"],
                "system/controlDict": f"// Required physical duration targetSpan = {dur_s} s, maxCo cap = 0.40\n" + broken_bundle["system/controlDict"],
            }

            prompt = (
                f"[Real-Solver Closed-Loop Transfer Case: {cid} | Group: {t_grp}]\n"
                "Inspect the broken OpenFOAM/blastFoam case files (`constant/phaseProperties`, `system/blockMeshDict`, `system/setFieldsDict`, `0/p`, `system/controlDict`) "
                "and synthesize the exact cross-dictionary repair specification so `blockMesh -> checkMesh -> setFields -> blastFoam` converges cleanly on Linux.\n"
                "Requirements:\n"
                "- Solve exact `charge_radius_m` matching `actual mass` and geometry noted in `phaseProperties`; snap `effective_detonation_point` to `center` if outside `0.95 * charge_radius_m`; restore `repaired_omega` to `omega_std` if `omega <= 0`.\n"
                "- Synchronize `aligned_patches` (sorted) with all patches in `system/blockMeshDict`.\n"
                "- Account for `convertToMeters` and `simpleGrading` in `blockMeshDict` to compute minimum cell size and Rankine-Hugoniot shock `safe_delta_t_s`, clamp `repaired_max_co` to `0.40`, and repair `repaired_end_time_s` to `targetSpan`.\n"
                "Return JSON ONLY with keys: charge_radius_m, effective_detonation_point, repaired_omega, aligned_patches, safe_delta_t_s, repaired_max_co, repaired_end_time_s."
            )

            tasks.append(
                RealSolverTransferTask(
                    case_id=cid,
                    template_group=t_grp,
                    task_prompt=prompt,
                    broken_raw_files=raw_for_agent,
                    case_blueprint=bp,
                    reference_repair=ref_repair,
                )
            )
    return tuple(tasks)


def parse_real_probe_metrics(probe_text: str, ambient_pa: float, n_probes: int = 3) -> dict[str, Any]:
    rows: list[tuple[str, list[str]]] = []
    for line in (probe_text or "").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        toks = s.split()
        if len(toks) >= 1 + n_probes:
            rows.append((toks[0], toks[1 : 1 + n_probes]))
    if len(rows) < 4:
        return {"valid": False, "peaks_pa": [], "impulses_pa_s": []}

    peaks: list[float] = []
    imps: list[float] = []
    for col in range(n_probes):
        try:
            m = _clean_and_integrate_probe(rows, col, ambient_pa, arrival_thresh_pa=500.0)
            peaks.append(m["peak_overpressure_pa"])
            imps.append(m["primary_impulse_pa_s"])
        except StopIteration:
            peaks.append(0.0)
            imps.append(0.0)
    monotonic = all(peaks[i] > peaks[i + 1] for i in range(len(peaks) - 1)) and peaks[0] >= 1000.0
    return {"valid": True, "peaks_pa": peaks, "impulses_pa_s": imps, "monotonic": monotonic}


def run_case_on_linux_tmp(
    files: dict[str, str],
    *,
    ssh_host: str = "tencent_agent_4c8g",
    timeout_s: int = 45,
) -> dict[str, Any]:
    """Execute a rendered OpenFOAM/blastFoam case inside isolated `/tmp/ch4-rsi-transfer-*` via SSH."""
    b64_payload = base64.b64encode(
        json.dumps({"files": files, "timeout_s": timeout_s}, ensure_ascii=False).encode("utf-8")
    ).decode("ascii")
    script_b64 = base64.b64encode(REMOTE_RUNNER_PY.encode("utf-8")).decode("ascii")
    remote_cmd = f"python3 -c 'import base64; exec(base64.b64decode(\"{script_b64}\").decode(\"utf-8\"))'"
    proc = subprocess.run(
        ["ssh", ssh_host, remote_cmd],
        input=b64_payload,
        text=True,
        capture_output=True,
        timeout=timeout_s + 25,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return {
            "ssh_error": proc.stderr[-500:],
            "blockMesh_rc": -1,
            "checkMesh_rc": -1,
            "mesh_ok": False,
            "setFields_rc": -1,
            "blastFoam_rc": -1,
            "solver_ended_cleanly": False,
            "probe_text": "",
        }
    return json.loads(proc.stdout.strip().splitlines()[-1])


def evaluate_real_transfer_response(
    task: RealSolverTransferTask,
    response_text: str,
    *,
    reference_probe_metrics: dict[str, Any] | None = None,
    ssh_host: str = "tencent_agent_4c8g",
) -> dict[str, Any]:
    """Apply agent repair JSON, execute real `blastFoam` in Linux `/tmp`, and score 5 physical stages."""
    parsed = extract_json_object(response_text)
    if parsed is None:
        return {
            "case_id": task.case_id,
            "template_group": task.template_group,
            "S1_mesh_ok": False,
            "S2_setfields_ok": False,
            "S3_solver_converged": False,
            "S4_wave_monotonic": False,
            "S5_physics_fidelity": False,
            "passed_closed_loop": False,
            "failure_stage": "JSON_PARSE_FAILURE",
        }

    rendered = render_openfoam_case_files(task.case_blueprint, parsed)
    run_out = run_case_on_linux_tmp(rendered, ssh_host=ssh_host)

    s1 = bool(run_out.get("blockMesh_rc") == 0 and run_out.get("mesh_ok"))
    s2 = bool(s1 and run_out.get("setFields_rc") == 0 and "Setting field region values" in run_out.get("setFields_tail", ""))
    max_co = run_out.get("max_courant_tail")
    s3 = bool(s2 and run_out.get("solver_ended_cleanly") and (max_co is None or max_co <= 0.55))

    p_metrics = parse_real_probe_metrics(run_out.get("probe_text", ""), task.case_blueprint["p0"]) if s3 else {"valid": False, "monotonic": False, "peaks_pa": [], "impulses_pa_s": []}
    s4 = bool(s3 and p_metrics.get("valid") and p_metrics.get("monotonic"))

    s5 = False
    peak_mape = None
    if s4 and reference_probe_metrics and reference_probe_metrics.get("peaks_pa"):
        ref_p = reference_probe_metrics["peaks_pa"]
        cand_p = p_metrics["peaks_pa"]
        errs = [abs(c - r) / max(1.0, abs(r)) for c, r in zip(cand_p, ref_p)]
        peak_mape = round(100.0 * sum(errs) / len(errs), 3)
        s5 = peak_mape <= 10.0
    elif s4 and reference_probe_metrics is None:
        s5 = True

    return {
        "case_id": task.case_id,
        "template_group": task.template_group,
        "S1_mesh_ok": s1,
        "S2_setfields_ok": s2,
        "S3_solver_converged": s3,
        "S4_wave_monotonic": s4,
        "S5_physics_fidelity": s5,
        "passed_closed_loop": s5,
        "peak_overpressure_mape_pct": peak_mape,
        "probe_peaks_pa": p_metrics.get("peaks_pa", []),
        "probe_impulses_pa_s": p_metrics.get("impulses_pa_s", []),
        "max_courant_tail": max_co,
    }
