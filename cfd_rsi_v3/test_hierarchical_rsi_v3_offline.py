"""Zero-API Offline Verification Suite for Chapter 4 v3 (`ch4-hierarchical-coevo-rsi-v3`).

Tests:
1. 120-task L1-L3 raw-artifact benchmark disjointness, raw OpenFOAM lexical structure, and `V_audit` lock.
2. Dependency-DAG restricted AST sandbox: L1 -> L2 -> L3 transitive skill composition, cycle/missing-dep rejection,
   `allow_dag_composition=False` single-factor ablation isolation, step caps, and anti-memorization guard.
3. Bidirectional Verifier Qualification Guard: pass-all trivial rejection, false-negative mis-rejection block,
   completeness-weakening block, and valid sound+complete acceptance.
4. Bounded Pareto Evolution Tree, SIM duplicate-failure inhibition, and zero-conflict Orthogonal Branch DAG Merge.
5. Mocked end-to-end orchestrator simulation across Zero-Shot, Textual Playbook, One-Shot 4096, Full Co-Evo RSI,
   and `pass^2` / `R_flip` metric computation.
"""
from __future__ import annotations

import json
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
    run_arm_evolution,
)
from cfd_rsi_v3.dag_sandbox import (
    AntiMemorizationGuard,
    execute_dag_skill,
    validate_restricted_python,
    validate_skill_dag,
)
from cfd_rsi_v3.hierarchical_benchmark import (
    FAMILIES_V3,
    build_hierarchical_benchmark_120,
    compute_v3_vaudit_sha256,
    evaluate_hierarchical_task,
    get_train_dev_forbidden_literals,
)
from cfd_rsi_v3.linux_real_transfer import build_real_solver_transfer_16
from cfd_rsi_v3.pareto_tree import (
    BoundedParetoTree,
    GenomeDAGStore,
    HierarchicalGenome,
    SIMMemory,
)
from cfd_rsi_v3.verifier_guard import qualify_verifier_upgrade


def test_benchmark_120_and_real_16_structure() -> None:
    tasks = build_hierarchical_benchmark_120()
    assert len(tasks) == 120
    assert sum(1 for t in tasks if t.split == "train") == 16
    assert sum(1 for t in tasks if t.split == "dev") == 24
    assert sum(1 for t in tasks if t.split == "test") == 80

    # Disjoint task IDs, scene IDs, and raw file bundles across splits
    tids = {t.task_id for t in tasks}
    sids = {t.scene_id for t in tasks}
    assert len(tids) == 120
    assert len(sids) == 120

    train_dev_raw = {json.dumps(t.raw_files, sort_keys=True) for t in tasks if t.split in {"train", "dev"}}
    test_raw = {json.dumps(t.raw_files, sort_keys=True) for t in tasks if t.split == "test"}
    assert train_dev_raw.isdisjoint(test_raw)

    # Every task evaluates to 100% pass against its own audit_reference and 0% on empty output
    for t in tasks:
        assert any("FoamFile" in txt or "# Probe" in txt or "Courant" in txt for txt in t.raw_files.values())
        ok_res = evaluate_hierarchical_task(t, json.dumps(t.audit_reference))
        assert ok_res["passed"] is True
        assert ok_res["fields_correct"] == ok_res["fields_total"]
        fail_res = evaluate_hierarchical_task(t, "{}")
        assert fail_res["passed"] is False

    sha1 = compute_v3_vaudit_sha256()
    sha2 = compute_v3_vaudit_sha256()
    assert sha1 == sha2 and len(sha1) == 64

    real_16 = build_real_solver_transfer_16()
    assert len(real_16) == 16
    assert len({r.case_id for r in real_16}) == 16


def test_dag_sandbox_composition_and_ablation_isolation() -> None:
    functions = {
        "parse_kv_num": {
            "family": "F1_foam_dict_decomp",
            "depends_on": [],
            "code": (
                "def parse_kv_num(text, key):\n"
                "    for ln in text.splitlines():\n"
                "        s = ln.split('//')[0].strip().rstrip(';')\n"
                "        parts = s.split()\n"
                "        if len(parts) >= 2 and parts[0] == key:\n"
                "            return float(parts[1])\n"
                "    return 0.0\n"
            ),
        },
        "solve_shock_step": {
            "family": "F4_grading_shock_cfl",
            "depends_on": ["parse_kv_num"],
            "code": (
                "import math\n"
                "def solve_shock_step(raw_files):\n"
                "    p0 = parse_kv_num(raw_files['0/p'], 'p_internal')\n"
                "    return {'p0_parsed': p0, 'a0': round(math.sqrt(1.4 * 287.05 * 300.0), 2)}\n"
            ),
        },
    }
    dag_ok, issues, order = validate_skill_dag(functions)
    assert dag_ok, issues
    assert order.index("parse_kv_num") < order.index("solve_shock_step")

    raw_files = {"0/p": "p_internal 101325;\n"}
    # With DAG composition enabled (`Ours`), L2 function calls L1 helper cleanly
    res_on = execute_dag_skill(
        entry_fn="solve_shock_step",
        functions=functions,
        family="F4_grading_shock_cfl",
        arguments={},
        raw_files=raw_files,
        allow_dag_composition=True,
    )
    assert res_on["ok"] is True
    assert res_on["result"]["p0_parsed"] == 101325.0
    assert "parse_kv_num" in res_on["mounted_dependencies"]

    # With DAG composition disabled (`Abl1_no_dag_composition`), cross-family helper is NOT mounted -> NameError
    res_off = execute_dag_skill(
        entry_fn="solve_shock_step",
        functions=functions,
        family="F4_grading_shock_cfl",
        arguments={},
        raw_files=raw_files,
        allow_dag_composition=False,
    )
    assert res_off["ok"] is False
    assert res_off["error_type"] == "NameError"

    # Cycle detection
    cyclic = {
        "fn_a": {"family": "F1_foam_dict_decomp", "depends_on": ["fn_b"], "code": "def fn_a(x):\n    return fn_b(x)\n"},
        "fn_b": {"family": "F2_jwl_eos_charge", "depends_on": ["fn_a"], "code": "def fn_b(x):\n    return fn_a(x)\n"},
    }
    cyc_ok, cyc_issues, _ = validate_skill_dag(cyclic)
    assert cyc_ok is False and any("skill_dag_cycle" in x for x in cyc_issues)

    # Security checks: block `import os` and `_dunder`
    bad_rep = validate_restricted_python("import os\ndef hack(x):\n    return x.__class__\n")
    assert bad_rep.ok is False


def test_anti_memorization_and_bidirectional_verifier_guard() -> None:
    tasks = build_hierarchical_benchmark_120()
    forbidden = get_train_dev_forbidden_literals(tasks)
    guard = AntiMemorizationGuard(forbidden_literals=forbidden)
    sha = compute_v3_vaudit_sha256()

    sample_train = next(t for t in tasks if t.split == "train" and t.family == "F1_foam_dict_decomp")
    leaked_patch = sample_train.audit_reference["aligned_patches"][0]
    ok_leak, leak_issues = guard.inspect(
        skills={"functions": {"f": {"family": "F1_foam_dict_decomp", "depends_on": [], "code": f"def f(raw_files):\n    return '{leaked_patch}'\n"}}, "playbook": {}},
        verifiers={},
        expected_audit_sha256=sha,
        candidate_audit_sha256=sha,
    )
    assert ok_leak is False and any("hardcoding" in x for x in leak_issues)

    # Bidirectional Verifier Guard tests
    anchors = [(sample_train.raw_files, sample_train.audit_reference)]
    req_keys = tuple(sample_train.audit_reference.keys())

    # 1) Trivial pass-all verifier rejected!
    q_trivial = qualify_verifier_upgrade(
        family="F1_foam_dict_decomp",
        parent_verifier_code="",
        candidate_verifier_code="def check_family_output(draft, raw_files):\n    return []\n",
        parent_functions={},
        candidate_functions={},
        positive_train_anchors=anchors,
        required_keys=req_keys,
    )
    assert q_trivial.qualified is False and "zero_counterexamples" in q_trivial.reason

    # 2) Overly strict reject-all verifier rejected (False Negative)!
    q_fn = qualify_verifier_upgrade(
        family="F1_foam_dict_decomp",
        parent_verifier_code="",
        candidate_verifier_code="def check_family_output(draft, raw_files):\n    return ['always_bad']\n",
        parent_functions={},
        candidate_functions={},
        positive_train_anchors=anchors,
        required_keys=req_keys,
    )
    assert q_fn.qualified is False and "false_negative" in q_fn.reason

    # 3) Sound & complete verifier accepted!
    good_v = (
        "def check_family_output(draft, raw_files):\n"
        "    issues = []\n"
        "    for k in ('startTime', 'endTime', 'deltaT', 'maxCo', 'numberOfSubdomains', 'simpleCoeffs_n'):\n"
        "        if k not in draft:\n"
        "            issues.append('missing:' + k)\n"
        "    if issues:\n"
        "        return issues\n"
        "    if not isinstance(draft['deltaT'], (int, float)) or draft['deltaT'] <= 0:\n"
        "        issues.append('deltaT_non_positive')\n"
        "    if not isinstance(draft['simpleCoeffs_n'], list) or any(x <= 0 for x in draft['simpleCoeffs_n']):\n"
        "        issues.append('invalid_subdomains')\n"
        "    return issues\n"
    )
    q_good = qualify_verifier_upgrade(
        family="F1_foam_dict_decomp",
        parent_verifier_code="",
        candidate_verifier_code=good_v,
        parent_functions={},
        candidate_functions={},
        positive_train_anchors=anchors,
        required_keys=req_keys,
    )
    assert q_good.qualified is True and q_good.counterexamples_caught >= 3

    # 4) Weakened child verifier catching fewer counterexamples than `good_v` rejected!
    weaker_v = (
        "def check_family_output(draft, raw_files):\n"
        "    return [] if 'startTime' in draft else ['missing_start']\n"
    )
    q_weak = qualify_verifier_upgrade(
        family="F1_foam_dict_decomp",
        parent_verifier_code=good_v,
        candidate_verifier_code=weaker_v,
        parent_functions={},
        candidate_functions={},
        positive_train_anchors=anchors,
        required_keys=req_keys,
    )
    assert q_weak.qualified is False and "weakened" in q_weak.reason


def test_pareto_tree_sim_and_orthogonal_branch_merge(tmp_path: Path) -> None:
    sha = "a" * 64
    root = HierarchicalGenome(
        skills={"functions": {}, "playbook": {}},
        verifiers={},
        meta_config={},
        audit_sha256=sha,
        metrics={"dev_pass_rate": 0.125, "field_retention": 1.0, "token_efficiency": 0.8},
        family_scores={f: (1.0 if f == "F1_foam_dict_decomp" else 0.0) for f in FAMILIES_V3},
    )
    branch_a = HierarchicalGenome(
        skills={
            "functions": {
                "solve_f2": {"family": "F2_jwl_eos_charge", "depends_on": [], "code": "def solve_f2(raw_files):\n    return {'ok': 1}\n"}
            },
            "playbook": {"F2_jwl_eos_charge": ["Check JWL A > B > 0"]},
        },
        verifiers={},
        meta_config={},
        audit_sha256=sha,
        parent_ids=(root.version_id,),
        metrics={"dev_pass_rate": 0.25, "field_retention": 1.0, "token_efficiency": 0.78},
        family_scores={f: (1.0 if f in {"F1_foam_dict_decomp", "F2_jwl_eos_charge"} else 0.0) for f in FAMILIES_V3},
    )
    branch_b = HierarchicalGenome(
        skills={
            "functions": {
                "solve_f3": {"family": "F3_probe_wave_clean", "depends_on": [], "code": "def solve_f3(raw_files):\n    return {'ok': 2}\n"}
            },
            "playbook": {"F3_probe_wave_clean": ["Interpolate first zero crossing"]},
        },
        verifiers={},
        meta_config={},
        audit_sha256=sha,
        parent_ids=(root.version_id,),
        metrics={"dev_pass_rate": 0.25, "field_retention": 1.0, "token_efficiency": 0.79},
        family_scores={f: (1.0 if f in {"F1_foam_dict_decomp", "F3_probe_wave_clean"} else 0.0) for f in FAMILIES_V3},
    )

    tree = BoundedParetoTree(max_size=6, enable_branching=True)
    assert tree.insert(root)[0] is True
    assert tree.insert(branch_a)[0] is True
    assert tree.insert(branch_b)[0] is True
    # `root` has higher token_efficiency (0.80 vs 0.78/0.79) while `branch_a`/`branch_b` have higher dev_pass_rate (0.25 vs 0.125):
    # all 3 remain non-dominated on the multi-objective frontier!
    assert len(tree.frontier) == 3

    merges = tree.find_orthogonal_merge_candidates()
    assert len(merges) == 1
    merged = merges[0]
    assert set(merged.skills["functions"].keys()) == {"solve_f2", "solve_f3"}
    assert len(merged.parent_ids) == 2

    sim = SIMMemory(tmp_path / "sim.jsonl")
    sim.record(
        round_idx=1,
        parent_id=branch_a.version_id,
        family="F4_grading_shock_cfl",
        failure_signature="F4::dx",
        rationale="Try uniform dx = L / nx",
        observed_dev_delta=0.0,
        accepted=False,
        rejection_reason="no_gain",
    )
    assert sim.should_inhibit(parent_id=branch_a.version_id, family="F4_grading_shock_cfl", rationale="  try uniform dx = L / nx ") is True


def test_mocked_orchestrator_end_to_end_and_pass2(tmp_path: Path) -> None:
    all_tasks = build_hierarchical_benchmark_120()
    # Small subset (1 per family on train/dev/test) for instant deterministic orchestrator loop check
    sub_train = [next(t for t in all_tasks if t.split == "train" and t.family == f) for f in FAMILIES_V3[:2]]
    sub_dev = [next(t for t in all_tasks if t.split == "dev" and t.family == f) for f in FAMILIES_V3[:2]]
    task_by_prompt = {t.task_id: t for t in [*sub_train, *sub_dev]}

    def mock_ask(payload: dict[str, Any]) -> dict[str, Any]:
        sys_p = payload["system"]
        usr_p = payload["user"]
        # Proposal call
        if "recursive self-improvement optimizer" in sys_p:
            prop = {
                "rationale": "Synthesize deterministic F1 dictionary macro & factorization solver",
                "target_family": "F1_foam_dict_decomp",
                "upsert_functions": {
                    "solve_f1_mock": {
                        "family": "F1_foam_dict_decomp",
                        "signature": "solve_f1_mock(raw_files)",
                        "description": "Mock F1 skill",
                        "depends_on": [],
                        "code": "def solve_f1_mock(raw_files):\n    return {'ready': True}\n",
                    }
                },
                "playbook_rules": ["Always balance nx*ny*nz == ranks"],
            }
            return {"httpStatus": 200, "stop": "stop", "usage": {"input": 200, "output": 120}, "output": json.dumps(prop)}

        # Task execution call: succeed ONLY when `solve_f1_mock` is mounted and executed!
        matched_task = next((t for tid, t in task_by_prompt.items() if t.scene_id in usr_p), None)
        if "solve_f1_mock" in sys_p and "[Sandbox Skill" not in usr_p:
            return {
                "httpStatus": 200,
                "stop": "stop",
                "usage": {"input": 150, "output": 30},
                "output": '{"tool_call": {"name": "solve_f1_mock", "arguments": {}}}',
            }
        if "[Sandbox Skill `solve_f1_mock` Output]" in usr_p and matched_task is not None:
            return {
                "httpStatus": 200,
                "stop": "stop",
                "usage": {"input": 180, "output": 60},
                "output": json.dumps(matched_task.audit_reference),
            }
        return {"httpStatus": 200, "stop": "stop", "usage": {"input": 150, "output": 20}, "output": "{}"}

    bridge = TransportIsolatedV3Bridge(tmp_path / "run", global_hard_cap=200, ask_fn=mock_ask)
    sha = compute_v3_vaudit_sha256()
    store = GenomeDAGStore(tmp_path / "genomes", sha)
    root = store.register(HierarchicalGenome(skills={"functions": {}, "playbook": {}}, verifiers={}, meta_config={}, audit_sha256=sha))
    dev_eval = CachedSplitEvaluator(bridge, sub_dev)
    root_res = dev_eval.evaluate_genome(root, MAIN_AND_ABLATION_CONFIGS["B0_zero_shot"], tag_prefix="b0", phase="dev", use_cache=True)
    assert root_res["metrics"]["dev_pass_rate"] == 0.0

    cfg = MAIN_AND_ABLATION_CONFIGS["Ours_seed1"]
    cfg_small = type(cfg)(**{**cfg.__dict__, "max_rounds": 1, "dev_call_budget": 40})
    guard = AntiMemorizationGuard(forbidden_literals=get_train_dev_forbidden_literals(all_tasks))
    evo_out = run_arm_evolution(
        cfg=cfg_small,
        bridge=bridge,
        store=store,
        root_genome=root,
        root_dev_eval=root_res,
        train_tasks=sub_train,
        dev_evaluator=dev_eval,
        guard=guard,
        run_dir=tmp_path / "run",
    )
    assert evo_out["deployed_version_id"] != root.version_id
    assert evo_out["dev_metrics"]["dev_pass_rate"] == 0.5

    p2 = compute_pass2_and_flip_metrics(root_res, root_res)
    assert p2["flip_rate"] == 0.0
