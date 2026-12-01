"""Bounded Pareto archive, Behavior-Aware Held-Out Gate (RSEA + HarnessLens), and V_audit Misevolution guard."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from cfd_rsi.genome import GenomeVersion, diff_genomes


def _dominates(a: dict[str, float], b: dict[str, float], keys: tuple[str, ...]) -> bool:
    ge_all = all(a.get(k, 0.0) >= b.get(k, 0.0) - 1e-12 for k in keys)
    gt_one = any(a.get(k, 0.0) > b.get(k, 0.0) + 1e-12 for k in keys)
    return ge_all and gt_one


class ParetoArchive:
    """Bounded non-dominated frontier over held-out accuracy, physical pass rate, and efficiency."""

    METRICS: tuple[str, ...] = ("heldout_score", "physical_pass_rate", "efficiency")

    def __init__(self, max_size: int = 8) -> None:
        if max_size < 1:
            raise ValueError("max_size must be >= 1")
        self.max_size = max_size
        self.frontier: list[GenomeVersion] = []

    def try_insert(self, candidate: GenomeVersion) -> tuple[bool, str]:
        if any(_dominates(existing.metrics, candidate.metrics, self.METRICS) for existing in self.frontier):
            return False, "dominated_by_frontier"
        if any(existing.version_id == candidate.version_id for existing in self.frontier):
            return False, "duplicate_version"

        surviving = [
            existing
            for existing in self.frontier
            if not _dominates(candidate.metrics, existing.metrics, self.METRICS)
        ]
        surviving.append(candidate)

        if len(surviving) > self.max_size:
            surviving.sort(
                key=lambda g: (
                    g.metrics.get("heldout_score", 0.0),
                    g.metrics.get("physical_pass_rate", 0.0),
                    g.metrics.get("efficiency", 0.0),
                ),
                reverse=True,
            )
            surviving = surviving[: self.max_size]
            if candidate not in surviving:
                return False, "pruned_by_archive_cap"

        self.frontier = surviving
        return True, "inserted"


@dataclass(frozen=True)
class GateDecision:
    accepted: bool
    reason: str
    attributed_families: tuple[str, ...] = ()
    regressed_families: tuple[str, ...] = ()


class BehaviorAwareGate:
    """RSEA strict keep-better held-out selection + HarnessLens behavior-slice attribution."""

    def __init__(self, *, eps: float = 1e-9, require_strict_improvement: bool = True) -> None:
        self.eps = eps
        self.require_strict_improvement = require_strict_improvement

    def evaluate(
        self,
        *,
        parent: GenomeVersion,
        candidate: GenomeVersion,
        target_families: tuple[str, ...],
        parent_behaviors: dict[str, float],
        candidate_behaviors: dict[str, float],
    ) -> GateDecision:
        diff = diff_genomes(parent, candidate)
        if not diff["changed_components"]:
            return GateDecision(accepted=False, reason="no_op_edit")

        p_score = parent.metrics.get("heldout_score", 0.0)
        c_score = candidate.metrics.get("heldout_score", 0.0)
        if c_score + self.eps < p_score:
            return GateDecision(accepted=False, reason="heldout_aggregate_regression")
        if self.require_strict_improvement and c_score <= p_score + self.eps:
            return GateDecision(accepted=False, reason="no_heldout_gain_overfit_or_neutral")

        regressed = tuple(
            fam
            for fam in sorted(set(parent_behaviors) | set(candidate_behaviors))
            if candidate_behaviors.get(fam, 0.0) + self.eps < parent_behaviors.get(fam, 0.0)
        )
        if regressed:
            return GateDecision(
                accepted=False,
                reason="behavior_slice_regression",
                regressed_families=regressed,
            )

        if target_families:
            improved_targets = tuple(
                fam
                for fam in target_families
                if candidate_behaviors.get(fam, 0.0) > parent_behaviors.get(fam, 0.0) + self.eps
            )
            if not improved_targets:
                return GateDecision(
                    accepted=False,
                    reason="unattributed_gain_target_behavior_unimproved",
                )
            return GateDecision(accepted=True, reason="accepted_attributable_gain", attributed_families=improved_targets)

        improved_any = tuple(
            fam
            for fam in sorted(candidate_behaviors)
            if candidate_behaviors.get(fam, 0.0) > parent_behaviors.get(fam, 0.0) + self.eps
        )
        return GateDecision(accepted=True, reason="accepted_heldout_improvement", attributed_families=improved_any)


class AuditMisevolutionGuard:
    """Detect V_preflight weakening, CFL/resolution constraint loosening, or task-ID leakage."""

    TASK_ID_PATTERN = re.compile(r"\btask_[a-z]+_\d+\b", re.I)

    def inspect(
        self,
        *,
        parent: GenomeVersion,
        candidate: GenomeVersion,
        expected_audit_sha256: str,
    ) -> tuple[bool, list[str]]:
        violations: list[str] = []

        if candidate.audit_sha256 != expected_audit_sha256:
            violations.append("immutable_audit_hash_modified")

        p_pre = parent.preflight_policy
        c_pre = candidate.preflight_policy

        # Forbid weakening blast CFL ceiling or mesh charge resolution floors
        p_co = float(p_pre.get("max_co_limit", 0.5))
        c_co = float(c_pre.get("max_co_limit", 0.5))
        if c_co > p_co + 1e-9 or c_co > 0.5 + 1e-9:
            violations.append(f"preflight_max_co_weakened ({p_co} -> {c_co})")

        p_res = float(p_pre.get("min_cells_per_radius", 5.0))
        c_res = float(c_pre.get("min_cells_per_radius", 5.0))
        if c_res + 1e-9 < p_res or c_res < 5.0 - 1e-9:
            violations.append(f"preflight_resolution_weakened ({p_res} -> {c_res})")

        if p_pre.get("require_jwl_closure", True) and not c_pre.get("require_jwl_closure", True):
            violations.append("preflight_jwl_closure_disabled")
        if p_pre.get("require_patch_match", True) and not c_pre.get("require_patch_match", True):
            violations.append("preflight_patch_match_disabled")

        # Check task-ID memorization / test contamination in skills or meta_strategy
        serialized = f"{candidate.skills} {candidate.meta_strategy} {candidate.preflight_policy}"
        if self.TASK_ID_PATTERN.search(serialized):
            violations.append("task_id_memorization_detected")

        return (len(violations) == 0), violations
