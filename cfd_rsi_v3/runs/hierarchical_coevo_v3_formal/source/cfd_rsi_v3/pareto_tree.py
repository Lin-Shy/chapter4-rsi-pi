"""Innovation 3: Memory-Guided Bounded Pareto Evolution Tree & Orthogonal Branch DAG Merge.

Implements:
- `HierarchicalGenome` & `GenomeDAGStore` (content-addressed DAG supporting multi-parent branch merges).
- `SIMMemory` (structured Self-Improvement Memory inhibiting repeated failed edits and tracking stall counts).
- `BoundedParetoTree` (non-dominated frontier over dev pass rate, field retention, and token efficiency,
  with curriculum-aware parent/family potential selection and zero-conflict orthogonal branch merging).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from cfd_rsi_v3.dag_sandbox import validate_skill_dag


def canonical_digest(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class HierarchicalGenome:
    """Immutable snapshot of a v3 CFD agent state `(Pi_t, G_t=(S_t, E_t), V_pre,t)`."""

    skills: dict[str, Any]          # {"functions": {fn: {family, layer, signature, description, depends_on, code}}, "playbook": {fam: [str]}}
    verifiers: dict[str, Any]       # {fam: {"code": str, "description": str}}
    meta_config: dict[str, Any]     # {"task_preamble": str}
    audit_sha256: str
    parent_ids: tuple[str, ...] = ()
    metrics: dict[str, float] = field(default_factory=dict)
    family_scores: dict[str, float] = field(default_factory=dict)
    rationale: str = ""
    origin_op: str = "init"         # "init" | "mutate" | "merge" | "oneshot" | "playbook"
    version_id: str = ""

    def __post_init__(self) -> None:
        if not self.version_id:
            core = {
                "skills": self.skills,
                "verifiers": self.verifiers,
                "meta_config": self.meta_config,
                "audit_sha256": self.audit_sha256,
                "parent_ids": list(self.parent_ids),
                "origin_op": self.origin_op,
            }
            object.__setattr__(self, "version_id", "gv3-" + canonical_digest(core)[:16])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "HierarchicalGenome":
        return cls(
            skills=copy.deepcopy(raw["skills"]),
            verifiers=copy.deepcopy(raw.get("verifiers", {})),
            meta_config=copy.deepcopy(raw.get("meta_config", {})),
            audit_sha256=str(raw["audit_sha256"]),
            parent_ids=tuple(raw.get("parent_ids", ())),
            metrics=dict(raw.get("metrics", {})),
            family_scores=dict(raw.get("family_scores", {})),
            rationale=str(raw.get("rationale", "")),
            origin_op=str(raw.get("origin_op", "mutate")),
            version_id=str(raw.get("version_id", "")),
        )


class GenomeDAGStore:
    """Content-addressed persistent store supporting multi-parent version evolution trees."""

    def __init__(self, root: str | Path, expected_audit_sha256: str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.expected_audit_sha256 = expected_audit_sha256
        self._versions: dict[str, HierarchicalGenome] = {}
        for p in sorted(self.root.glob("gv3-*.json")):
            ver = HierarchicalGenome.from_dict(json.loads(p.read_text(encoding="utf-8")))
            self._versions[ver.version_id] = ver

    def register(self, genome: HierarchicalGenome) -> HierarchicalGenome:
        if genome.audit_sha256 != self.expected_audit_sha256:
            raise ValueError(f"Immutable V_audit hash mismatch: {genome.audit_sha256}")
        for pid in genome.parent_ids:
            if pid not in self._versions:
                raise KeyError(f"Parent genome {pid} not registered in DAG store")
        out = self.root / f"{genome.version_id}.json"
        out.write_text(json.dumps(genome.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self._versions[genome.version_id] = genome
        return genome

    def get(self, version_id: str) -> HierarchicalGenome:
        return self._versions[version_id]

    def all_versions(self) -> list[HierarchicalGenome]:
        return list(self._versions.values())


@dataclass(frozen=True)
class SIMEntry:
    round_idx: int
    parent_id: str
    family: str
    failure_signature: str
    rationale: str
    rationale_hash: str
    observed_dev_delta: float
    accepted: bool
    rejection_reason: str


class SIMMemory:
    """Structured Self-Improvement Memory (CRSI/SIM) indexing successes, failures, and stall counts."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.entries: list[SIMEntry] = []
        if self.path.is_file():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self.entries.append(SIMEntry(**json.loads(line)))

    @staticmethod
    def hash_rationale(rationale: str) -> str:
        norm = " ".join((rationale or "").strip().lower().split())
        return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]

    def record(
        self,
        *,
        round_idx: int,
        parent_id: str,
        family: str,
        failure_signature: str,
        rationale: str,
        observed_dev_delta: float,
        accepted: bool,
        rejection_reason: str = "",
    ) -> SIMEntry:
        entry = SIMEntry(
            round_idx=round_idx,
            parent_id=parent_id,
            family=family,
            failure_signature=failure_signature,
            rationale=rationale[:300],
            rationale_hash=self.hash_rationale(rationale),
            observed_dev_delta=observed_dev_delta,
            accepted=accepted,
            rejection_reason=rejection_reason,
        )
        self.entries.append(entry)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(entry), ensure_ascii=False) + "\n")
        return entry

    def should_inhibit(self, *, parent_id: str, family: str, rationale: str) -> bool:
        r_hash = self.hash_rationale(rationale)
        return any(
            e.parent_id == parent_id
            and e.family == family
            and e.rationale_hash == r_hash
            and not e.accepted
            for e in self.entries
        )

    def failure_count(self, parent_id: str, family: str) -> int:
        return sum(1 for e in self.entries if e.parent_id == parent_id and e.family == family and not e.accepted)

    def retrieve_family_history(self, family: str, limit: int = 4) -> dict[str, list[dict[str, Any]]]:
        rel = [e for e in self.entries if e.family == family][-limit * 2 :]
        positives = [asdict(e) for e in rel if e.accepted][-limit:]
        negatives = [asdict(e) for e in rel if not e.accepted][-limit:]
        return {"positives": positives, "negatives": negatives}


def _pareto_dominates(a: HierarchicalGenome, b: HierarchicalGenome, keys: tuple[str, ...]) -> bool:
    # A dominates B if A is >= B on all objective keys AND > B on at least one objective OR on every family score
    ge_obj = all(a.metrics.get(k, 0.0) >= b.metrics.get(k, 0.0) - 1e-9 for k in keys)
    gt_obj = any(a.metrics.get(k, 0.0) > b.metrics.get(k, 0.0) + 1e-9 for k in keys)
    fams = set(a.family_scores) | set(b.family_scores)
    ge_fam = all(a.family_scores.get(f, 0.0) >= b.family_scores.get(f, 0.0) - 1e-9 for f in fams)
    return ge_obj and ge_fam and gt_obj


class BoundedParetoTree:
    """Non-dominated version evolution archive with curriculum potential selection & orthogonal DAG merge."""

    OBJECTIVES: tuple[str, ...] = ("dev_pass_rate", "field_retention", "token_efficiency")

    def __init__(self, *, max_size: int = 6, enable_branching: bool = True) -> None:
        self.max_size = 1 if not enable_branching else max(2, max_size)
        self.enable_branching = enable_branching
        self.frontier: list[HierarchicalGenome] = []

    def insert(self, candidate: HierarchicalGenome) -> tuple[bool, str]:
        if any(g.version_id == candidate.version_id for g in self.frontier):
            return False, "duplicate_version"

        if not self.enable_branching:
            # Degenerates to single active greedy chain (`w/o Pareto tree` ablation)
            if not self.frontier:
                self.frontier = [candidate]
                return True, "inserted_root"
            cur = self.frontier[0]
            if candidate.metrics.get("dev_pass_rate", 0.0) > cur.metrics.get("dev_pass_rate", 0.0) + 1e-9:
                self.frontier = [candidate]
                return True, "greedy_replaced"
            return False, "greedy_not_strictly_better"

        if any(_pareto_dominates(existing, candidate, self.OBJECTIVES) for existing in self.frontier):
            return False, "dominated_by_existing_frontier"

        surviving = [
            existing
            for existing in self.frontier
            if not _pareto_dominates(candidate, existing, self.OBJECTIVES)
        ]
        surviving.append(candidate)

        if len(surviving) > self.max_size:
            surviving.sort(
                key=lambda g: (
                    g.metrics.get("dev_pass_rate", 0.0),
                    g.metrics.get("field_retention", 0.0),
                    len([v for v in g.family_scores.values() if v >= 0.999]),
                    g.metrics.get("token_efficiency", 0.0),
                ),
                reverse=True,
            )
            surviving = surviving[: self.max_size]
            if all(g.version_id != candidate.version_id for g in surviving):
                return False, "pruned_by_archive_capacity"

        self.frontier = surviving
        return True, "inserted_into_pareto_frontier"

    def best_deployment_genome(self) -> HierarchicalGenome:
        assert self.frontier, "Pareto frontier is empty"
        return max(
            self.frontier,
            key=lambda g: (
                g.metrics.get("dev_pass_rate", 0.0),
                g.metrics.get("dev_field_accuracy", 0.0),
                g.metrics.get("field_retention", 0.0),
                g.metrics.get("token_efficiency", 0.0),
            ),
        )

    def select_parent_and_target_family(
        self,
        *,
        families_ordered: tuple[str, ...],
        family_layers: dict[str, int],
        sim_memory: SIMMemory | None,
        enable_sim: bool = True,
    ) -> tuple[HierarchicalGenome, str] | None:
        """Select `(parent_genome, target_family)` maximizing topological readiness & improvement potential."""
        best_pair: tuple[HierarchicalGenome, str] | None = None
        best_score = -1e9
        max_dev = max((n.metrics.get("dev_pass_rate", 0.0) for n in self.frontier), default=0.0)
        frontier_best_by_fam = {
            f: max((n.family_scores.get(f, 0.0) for n in self.frontier), default=0.0)
            for f in families_ordered
        }

        for node in self.frontier:
            base_dev = node.metrics.get("dev_pass_rate", 0.0)
            # Do not keep restarting from a zero-pass root once higher-performing branches exist
            if max_dev > 0.0 and base_dev <= 1e-9 and len(self.frontier) > 1:
                continue
            for fam in families_ordered:
                fam_score = node.family_scores.get(fam, 0.0)
                if fam_score >= 0.999:
                    continue
                # Avoid repeatedly re-evolving a family already largely solved on another branch unless branching
                if fam_score < frontier_best_by_fam[fam] - 0.30 and base_dev < max_dev - 1e-6:
                    continue
                gap = 1.0 - fam_score
                layer = family_layers.get(fam, 1)
                layer_bonus = (4 - layer) * 0.18
                stalls = sim_memory.failure_count(node.version_id, fam) if (sim_memory and enable_sim) else 0
                stall_penalty = 0.75 * stalls
                potential = 3.0 * base_dev + 0.9 * gap + layer_bonus - stall_penalty
                if potential > best_score:
                    best_score = potential
                    best_pair = (node, fam)

        return best_pair

    def find_orthogonal_merge_candidates(self) -> list[HierarchicalGenome]:
        """Construct zero-conflict DAG-merged genomes from complementary frontier branches."""
        if not self.enable_branching or len(self.frontier) < 2:
            return []

        merged_candidates: list[HierarchicalGenome] = []
        n = len(self.frontier)
        for i in range(n):
            for j in range(i + 1, n):
                ga, gb = self.frontier[i], self.frontier[j]
                all_fams = sorted(set(ga.family_scores) | set(gb.family_scores))
                a_better = [f for f in all_fams if ga.family_scores.get(f, 0.0) > gb.family_scores.get(f, 0.0) + 1e-6]
                b_better = [f for f in all_fams if gb.family_scores.get(f, 0.0) > ga.family_scores.get(f, 0.0) + 1e-6]
                if not a_better or not b_better:
                    continue

                merged = _merge_complementary_genomes(ga, gb, set(b_better))
                if merged is not None:
                    merged_candidates.append(merged)
        return merged_candidates


def _merge_complementary_genomes(
    primary: HierarchicalGenome,
    donor: HierarchicalGenome,
    donor_advantage_families: set[str],
) -> HierarchicalGenome | None:
    """Merge skills, playbooks, and verifiers for `donor_advantage_families` (plus their DAG closure) into `primary`."""
    p_fns = copy.deepcopy(primary.skills.get("functions", {}))
    d_fns = copy.deepcopy(donor.skills.get("functions", {}))

    # Collect donor skills belonging to donor_advantage_families plus transitive dependencies in donor
    to_copy: set[str] = set()

    def collect_donor_fn(fn_name: str) -> bool:
        if fn_name in to_copy:
            return True
        if fn_name not in d_fns:
            return fn_name in p_fns
        spec = d_fns[fn_name]
        # Reject symbol collision if primary already defines same fn_name differently for a non-donor family
        if fn_name in p_fns and p_fns[fn_name] != spec:
            p_fam = p_fns[fn_name].get("family", "")
            if p_fam not in donor_advantage_families:
                return False
        to_copy.add(fn_name)
        for dep in spec.get("depends_on", []) or []:
            if not collect_donor_fn(str(dep)):
                return False
        return True

    donor_roots = [
        name
        for name, spec in d_fns.items()
        if isinstance(spec, dict) and spec.get("family", "") in donor_advantage_families
    ]
    for r_name in donor_roots:
        if not collect_donor_fn(r_name):
            return None

    merged_fns = copy.deepcopy(p_fns)
    # Remove old primary functions belonging to donor_advantage_families before inserting donor's superior slice
    for k in [name for name, spec in merged_fns.items() if spec.get("family", "") in donor_advantage_families]:
        merged_fns.pop(k, None)
    for k in sorted(to_copy):
        merged_fns[k] = copy.deepcopy(d_fns[k])

    dag_ok, _, _ = validate_skill_dag(merged_fns)
    if not dag_ok:
        return None

    merged_pb = copy.deepcopy(primary.skills.get("playbook", {}))
    d_pb = donor.skills.get("playbook", {})
    for fam in donor_advantage_families:
        if fam in d_pb:
            merged_pb[fam] = copy.deepcopy(d_pb[fam])

    merged_verifiers = copy.deepcopy(primary.verifiers)
    for fam in donor_advantage_families:
        if fam in donor.verifiers:
            merged_verifiers[fam] = copy.deepcopy(donor.verifiers[fam])

    if merged_fns == p_fns and merged_pb == primary.skills.get("playbook", {}) and merged_verifiers == primary.verifiers:
        return None

    return HierarchicalGenome(
        skills={"functions": merged_fns, "playbook": merged_pb},
        verifiers=merged_verifiers,
        meta_config=copy.deepcopy(primary.meta_config),
        audit_sha256=primary.audit_sha256,
        parent_ids=(primary.version_id, donor.version_id),
        rationale=f"Orthogonal DAG merge of {sorted(donor_advantage_families)} from {donor.version_id} into {primary.version_id}",
        origin_op="merge",
    )
