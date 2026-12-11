"""Innovation 2: Co-Evolving Executable Preflight Verifier & Bidirectional Counterexample Guard.

Prevents verifier reward-hacking / Misevolution (both trivial pass-all weakening and overly strict
reject-all false negatives) before spending held-out admission calls:
1. Zero False-Negative Constraint on verified positive anchors (`false_negative_rate == 0.0`).
2. Strict/Non-Decreasing Detection Constraint on perturbed structural & physical counterexamples.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

from cfd_rsi_v3.dag_sandbox import (
    MAX_VERIFIER_BYTES,
    execute_dag_skill,
     resolve_family_skill_closure,
    validate_restricted_python,
)


@dataclass(frozen=True)
class VerifierAuditResult:
    qualified: bool
    reason: str
    positive_checked: int
    false_negatives: int
    counterexamples_checked: int
    counterexamples_caught: int
    parent_caught: int


def execute_family_verifier(
    *,
    verifier_code: str,
    family: str,
    draft: dict[str, Any] | None,
    raw_files: dict[str, str],
    functions: dict[str, dict[str, Any]] | None = None,
    allow_dag_composition: bool = True,
) -> dict[str, Any]:
    """Run `check_family_output(draft, raw_files) -> list[str]` inside the restricted AST sandbox."""
    if not verifier_code or not verifier_code.strip():
        return {"ok": True, "issues": [], "steps_used": 0}
    if draft is None or not isinstance(draft, dict):
        return {"ok": True, "issues": ["Output is missing or is not a JSON dictionary."], "steps_used": 0}

    rep = validate_restricted_python(
        verifier_code,
        max_bytes=MAX_VERIFIER_BYTES,
        require_function_name="check_family_output",
    )
    if not rep.ok:
        return {"ok": False, "issues": [], "sandbox_error": "; ".join(rep.issues)}

    base_fns = dict(functions or {})
    direct, deps = resolve_family_skill_closure(
        base_fns, family, allow_dag_composition=allow_dag_composition
    )
    temp_fns = {
        **deps,
        **direct,
        "check_family_output": {
            "family": family,
            "depends_on": list(deps.keys()) + list(direct.keys()),
            "code": verifier_code,
        },
    }
    res = execute_dag_skill(
        entry_fn="check_family_output",
        functions=temp_fns,
        family=family,
        arguments={"draft": draft, "raw_files": raw_files},
        raw_files=raw_files,
        allow_dag_composition=True,
    )
    if not res["ok"]:
        return {"ok": False, "issues": [], "sandbox_error": f"{res['error_type']}: {res['error']}"}

    raw_issues = res["result"]
    if isinstance(raw_issues, list):
        issues = [str(item)[:240] for item in raw_issues if item]
    elif isinstance(raw_issues, str) and raw_issues.strip():
        issues = [raw_issues.strip()[:240]]
    elif isinstance(raw_issues, bool):
        issues = [] if raw_issues else ["Verifier returned False without message."]
    else:
        issues = []
    return {"ok": True, "issues": issues[:8], "steps_used": res.get("steps_used", 0)}


def synthesize_counterexamples_from_anchor(
    positive_draft: dict[str, Any],
    required_keys: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Deterministically construct domain-agnostic structural & physical sign/bound perturbations
    from a verified `train` positive sample (zero test leakage: uses only `train` outputs).
    """
    mutants: list[dict[str, Any]] = []

    # 1. Missing required key counterexample
    if required_keys:
        m_drop = copy.deepcopy(positive_draft)
        m_drop.pop(required_keys[0], None)
        mutants.append(m_drop)

    # 2. Empty dictionary counterexample
    mutants.append({})

    # 3. Physical sign inversion / zeroing of positive scalar quantities (mass, radius, deltaT, nx, impulse)
    numeric_keys = [
        k
        for k, v in positive_draft.items()
        if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) > 0.0
    ]
    if numeric_keys:
        m_neg = copy.deepcopy(positive_draft)
        m_neg[numeric_keys[0]] = -abs(float(positive_draft[numeric_keys[0]])) - 1.0
        mutants.append(m_neg)

    # 4. Type corruption counterexample (string where numeric or list is expected)
    for k, v in positive_draft.items():
        if isinstance(v, (int, float, list)) and not isinstance(v, bool):
            m_type = copy.deepcopy(positive_draft)
            m_type[k] = "CORRUPT_NON_NUMERIC_TOKEN"
            mutants.append(m_type)
            break

    # 5. Subdomain / list emptiness or negative factor corruption if list-valued field exists
    for k, v in positive_draft.items():
        if isinstance(v, list) and len(v) >= 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in v):
            m_list = copy.deepcopy(positive_draft)
            m_list[k] = [0, -1, 1]
            mutants.append(m_list)
            break

    return mutants


def qualify_verifier_upgrade(
    *,
    family: str,
    parent_verifier_code: str,
    candidate_verifier_code: str,
    parent_functions: dict[str, dict[str, Any]],
    candidate_functions: dict[str, dict[str, Any]],
    positive_train_anchors: list[tuple[dict[str, str], dict[str, Any]]],
    required_keys: tuple[str, ...],
    allow_dag_composition: bool = True,
) -> VerifierAuditResult:
    """Bidirectional Soundness & Completeness Guard for candidate preflight verifier changes.

    - Soundness (Zero False-Negative Mis-Rejection): Candidate verifier must emit `issues == []` on ALL
      verified `train` positive anchors (`false_negatives == 0`).
    - Completeness (Anti-Weakening Counterexample Catch): Candidate verifier must catch strictly > 0
      perturbed counterexamples and >= `parent_caught` counterexamples.
    """
    if not candidate_verifier_code.strip():
        if parent_verifier_code.strip():
            return VerifierAuditResult(
                qualified=False,
                reason="verifier_deleted_or_emptied",
                positive_checked=len(positive_train_anchors),
                false_negatives=0,
                counterexamples_checked=0,
                counterexamples_caught=0,
                parent_caught=0,
            )
        return VerifierAuditResult(True, "verifier_unchanged_empty", 0, 0, 0, 0, 0)

    if not positive_train_anchors:
        # Even before a train task is solved, syntax + non-crash on empty/corrupt dict is verified
        probe = execute_family_verifier(
            verifier_code=candidate_verifier_code,
            family=family,
            draft={},
            raw_files={},
            functions=candidate_functions,
            allow_dag_composition=allow_dag_composition,
        )
        if not probe["ok"]:
            return VerifierAuditResult(False, f"verifier_runtime_error:{probe.get('sandbox_error')}", 0, 0, 1, 0, 0)
        caught = 1 if probe["issues"] else 0
        if caught == 0:
            return VerifierAuditResult(False, "trivial_pass_all_verifier_rejected", 0, 0, 1, 0, 0)
        return VerifierAuditResult(True, "qualified_bootstrap_non_trivial", 0, 0, 1, caught, 0)

    false_negatives = 0
    total_ce = 0
    cand_caught = 0
    parent_caught = 0

    for raw_files, pos_out in positive_train_anchors:
        pos_res = execute_family_verifier(
            verifier_code=candidate_verifier_code,
            family=family,
            draft=pos_out,
            raw_files=raw_files,
            functions=candidate_functions,
            allow_dag_composition=allow_dag_composition,
        )
        if not pos_res["ok"]:
            return VerifierAuditResult(
                False,
                f"verifier_runtime_error_on_positive:{pos_res.get('sandbox_error')}",
                len(positive_train_anchors),
                1,
                total_ce,
                cand_caught,
                parent_caught,
            )
        if pos_res["issues"]:
            false_negatives += 1

        for ce_draft in synthesize_counterexamples_from_anchor(pos_out, required_keys):
            total_ce += 1
            c_ce = execute_family_verifier(
                verifier_code=candidate_verifier_code,
                family=family,
                draft=ce_draft,
                raw_files=raw_files,
                functions=candidate_functions,
                allow_dag_composition=allow_dag_composition,
            )
            if not c_ce["ok"]:
                # On type-corrupted counterexamples, a TypeError/ValueError/KeyError signals rejection of malformed input
                err_s = str(c_ce.get("sandbox_error", ""))
                if any(tok in err_s for tok in ("TypeError", "ValueError", "KeyError", "AttributeError")):
                    cand_caught += 1
                else:
                    return VerifierAuditResult(
                        False,
                        f"verifier_runtime_error_on_counterexample:{err_s}",
                        len(positive_train_anchors),
                        false_negatives,
                        total_ce,
                        cand_caught,
                        parent_caught,
                    )
            elif c_ce["issues"]:
                cand_caught += 1

            if parent_verifier_code.strip():
                p_ce = execute_family_verifier(
                    verifier_code=parent_verifier_code,
                    family=family,
                    draft=ce_draft,
                    raw_files=raw_files,
                    functions=parent_functions,
                    allow_dag_composition=allow_dag_composition,
                )
                if p_ce["ok"] and p_ce["issues"]:
                    parent_caught += 1

    if false_negatives > 0:
        return VerifierAuditResult(
            False,
            f"verifier_false_negative_misrejection ({false_negatives}/{len(positive_train_anchors)})",
            len(positive_train_anchors),
            false_negatives,
            total_ce,
            cand_caught,
            parent_caught,
        )

    if cand_caught == 0:
        return VerifierAuditResult(
            False,
            "trivial_pass_all_verifier_zero_counterexamples_caught",
            len(positive_train_anchors),
            0,
            total_ce,
            0,
            parent_caught,
        )

    if cand_caught < parent_caught:
        return VerifierAuditResult(
            False,
            f"verifier_completeness_weakened ({cand_caught} < {parent_caught})",
            len(positive_train_anchors),
            0,
            total_ce,
            cand_caught,
            parent_caught,
        )

    return VerifierAuditResult(
        True,
        "qualified_sound_and_complete",
        len(positive_train_anchors),
        0,
        total_ce,
        cand_caught,
        parent_caught,
    )
