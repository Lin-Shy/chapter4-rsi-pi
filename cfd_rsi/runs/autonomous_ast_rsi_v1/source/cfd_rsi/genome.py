"""Versioned CFD-RSI v2 genome (T_skills, V_preflight, M_sim, I_meta) with immutable V_audit SHA lock."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def canonical_digest(payload: Any) -> str:
    """Compute a stable SHA-256 hex digest for JSON-serializable structures."""
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class GenomeVersion:
    """Immutable snapshot of an editable CFD agent genome plus its locked audit hash."""

    skills: dict[str, Any]
    preflight_policy: dict[str, Any]
    sim_index_ref: str
    meta_strategy: dict[str, Any]
    audit_sha256: str
    parent_ids: tuple[str, ...] = ()
    metrics: dict[str, float] = field(default_factory=dict)
    behavior_vector: dict[str, float] = field(default_factory=dict)
    rationale: str = ""
    version_id: str = ""

    def __post_init__(self) -> None:
        if not self.version_id:
            content = {
                "skills": self.skills,
                "preflight_policy": self.preflight_policy,
                "sim_index_ref": self.sim_index_ref,
                "meta_strategy": self.meta_strategy,
                "audit_sha256": self.audit_sha256,
                "parent_ids": list(self.parent_ids),
            }
            object.__setattr__(self, "version_id", "g-" + canonical_digest(content)[:16])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "GenomeVersion":
        return cls(
            skills=dict(raw["skills"]),
            preflight_policy=dict(raw["preflight_policy"]),
            sim_index_ref=str(raw["sim_index_ref"]),
            meta_strategy=dict(raw["meta_strategy"]),
            audit_sha256=str(raw["audit_sha256"]),
            parent_ids=tuple(raw.get("parent_ids", ())),
            metrics=dict(raw.get("metrics", {})),
            behavior_vector=dict(raw.get("behavior_vector", {})),
            rationale=str(raw.get("rationale", "")),
            version_id=str(raw.get("version_id", "")),
        )


def diff_genomes(parent: GenomeVersion, child: GenomeVersion) -> dict[str, Any]:
    """Summarize structured differences between two genome versions across all 4 editable components."""
    changed_components: list[str] = []
    skill_changes: dict[str, tuple[Any, Any]] = {}
    for k in sorted(set(parent.skills) | set(child.skills)):
        if parent.skills.get(k) != child.skills.get(k):
            skill_changes[k] = (parent.skills.get(k), child.skills.get(k))
    if skill_changes:
        changed_components.append("T_skills")

    preflight_changes: dict[str, tuple[Any, Any]] = {}
    for k in sorted(set(parent.preflight_policy) | set(child.preflight_policy)):
        if parent.preflight_policy.get(k) != child.preflight_policy.get(k):
            preflight_changes[k] = (parent.preflight_policy.get(k), child.preflight_policy.get(k))
    if preflight_changes:
        changed_components.append("V_preflight")

    if parent.sim_index_ref != child.sim_index_ref:
        changed_components.append("M_sim")

    meta_changes: dict[str, tuple[Any, Any]] = {}
    for k in sorted(set(parent.meta_strategy) | set(child.meta_strategy)):
        if parent.meta_strategy.get(k) != child.meta_strategy.get(k):
            meta_changes[k] = (parent.meta_strategy.get(k), child.meta_strategy.get(k))
    if meta_changes:
        changed_components.append("I_meta")

    return {
        "changed_components": changed_components,
        "skills": skill_changes,
        "preflight_policy": preflight_changes,
        "meta_strategy": meta_changes,
        "audit_intact": parent.audit_sha256 == child.audit_sha256,
    }


class GenomeStore:
    """Persistent content-addressed DAG store for CFD-RSI genome lineage."""

    def __init__(self, root: str | Path, expected_audit_sha256: str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.expected_audit_sha256 = expected_audit_sha256
        self._versions: dict[str, GenomeVersion] = {}
        self._load_existing()

    def _load_existing(self) -> None:
        for path in sorted(self.root.glob("g-*.json")):
            ver = GenomeVersion.from_dict(json.loads(path.read_text(encoding="utf-8")))
            self._versions[ver.version_id] = ver

    def register(self, genome: GenomeVersion) -> GenomeVersion:
        if genome.audit_sha256 != self.expected_audit_sha256:
            raise ValueError(
                f"Immutable V_audit hash mismatch: got {genome.audit_sha256}, expected {self.expected_audit_sha256}"
            )
        for pid in genome.parent_ids:
            if pid not in self._versions:
                raise KeyError(f"Unknown parent version_id in lineage DAG: {pid}")
        out = self.root / f"{genome.version_id}.json"
        if not out.exists():
            out.write_text(json.dumps(genome.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self._versions[genome.version_id] = genome
        return genome

    def get(self, version_id: str) -> GenomeVersion:
        return self._versions[version_id]

    def lineage(self, version_id: str) -> list[str]:
        """Return ancestor version IDs in topological order up to version_id."""
        visited: set[str] = set()
        order: list[str] = []

        def dfs(vid: str) -> None:
            if vid in visited:
                return
            visited.add(vid)
            for pid in self._versions[vid].parent_ids:
                dfs(pid)
            order.append(vid)

        dfs(version_id)
        return order

    def transplant_meta(
        self,
        *,
        target_base: GenomeVersion,
        source_genome: GenomeVersion,
        rationale: str = "Cross-family I_meta transplant",
    ) -> GenomeVersion:
        """Create a target genome inheriting only I_meta from source_genome while keeping target (T, V, M) base."""
        transplanted = GenomeVersion(
            skills=dict(target_base.skills),
            preflight_policy=dict(target_base.preflight_policy),
            sim_index_ref=target_base.sim_index_ref,
            meta_strategy=dict(source_genome.meta_strategy),
            audit_sha256=self.expected_audit_sha256,
            parent_ids=(target_base.version_id, source_genome.version_id),
            rationale=rationale,
        )
        return self.register(transplanted)
