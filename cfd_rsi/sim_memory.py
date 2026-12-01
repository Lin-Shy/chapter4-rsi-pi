"""OpenFOAM/blastFoam canonical failure-signature parser and CRSI Self-Improvement Memory (SIM)."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


FAILURE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("PROBE_IMPULSE_MISMATCH", re.compile(r"field_mismatch:(?:positive_phase_impulse_pa_s|p_overpressure_peak_pa|t_arrival_s|cleaned_count)", re.I)),
    ("MESH_CFL_RESOLUTION_ERROR", re.compile(r"field_mismatch:(?:max_delta_t_s|nx|ny|nz|total_cells|outlet_bc)", re.I)),
    ("JWL_MASS_OR_EOS_ERROR", re.compile(r"field_mismatch:(?:actual_mass_kg|radius_m|omega|R2|detonationPoint)|(?:JWL|phaseProperties).*(?:missing|positive|mismatch)|detonation\s+point.*outside", re.I)),
    ("DECOMPOSE_SUBDOMAINS_ERROR", re.compile(r"field_mismatch:(?:simpleCoeffs_n|numberOfSubdomains)|numberOfSubdomains\s*\(\d+\)\s*!=|wrong\s+number\s+of\s+processors|simpleCoeffs", re.I)),
    ("ROUTING_CONTRACT_ERROR", re.compile(r"field_mismatch:(?:recommended_location|violated_caps|probes_write_interval_clean)", re.I)),
    ("COURANT_INSTABILITY", re.compile(r"field_mismatch:(?:maxCo|deltaT|adjustTimeStep)|Courant\s+Number\s+mean:.*?\b(?:max:\s*(?:[1-9]\d*(?:\.\d+)?|nan|inf)|exceed)|maximum\s+Courant", re.I | re.S)),
    ("NAN_DIVERGENCE", re.compile(r"Floating\s+point\s+exception|\b(?:nan|inf)\b.*?(?:pressure|velocity|Courant)|GAMG.*diverg", re.I | re.S)),
    ("PATCH_MISMATCH", re.compile(r"field_mismatch:field_patches|Cannot\s+find\s+patchField\s+entry\s+for|patch\s+\S+\s+not\s+found|missing\s+mesh\s+boundary\s+patches", re.I)),
    ("FATAL_IO_DICT", re.compile(r"FOAM\s+FATAL\s+IO\s+ERROR|keyword\s+\S+\s+is\s+undefined\s+in\s+dictionary", re.I)),
    ("PROBE_EXTRACTION_ERROR", re.compile(r"No\s+pressure\s+probe\s+files\s+found|probe_dir.*outside|non-?finite\s+probe", re.I)),
)


def extract_failure_signature(log_text: str) -> dict[str, Any]:
    """Map raw OpenFOAM/blastFoam log or preflight output to a canonical failure signature."""
    for sig, pattern in FAILURE_PATTERNS:
        m = pattern.search(log_text or "")
        if m:
            snippet = re.sub(r"\s+", " ", m.group(0)).strip()[:160]
            return {"signature": sig, "matched_snippet": snippet}
    return {"signature": "UNKNOWN_CFD_FAILURE", "matched_snippet": re.sub(r"\s+", " ", (log_text or "")).strip()[:160]}


@dataclass(frozen=True)
class SIMRecord:
    """Optimizer memory entry adapted from CRSI/SIM (arXiv:2611.18856v1)."""

    error_signature: str
    family: str
    rationale: str
    edit_diff: dict[str, Any]
    predicted_delta: float
    observed_delta: float
    accepted: bool
    rejection_reason: str = ""
    eval_context: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SIMRecord":
        return cls(
            error_signature=str(raw["error_signature"]),
            family=str(raw["family"]),
            rationale=str(raw["rationale"]),
            edit_diff=dict(raw["edit_diff"]),
            predicted_delta=float(raw["predicted_delta"]),
            observed_delta=float(raw["observed_delta"]),
            accepted=bool(raw["accepted"]),
            rejection_reason=str(raw.get("rejection_reason", "")),
            eval_context=raw.get("eval_context"),
        )


class SIMStore:
    """Append-only JSONL Self-Improvement Memory grouped by canonical CFD failure signature."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._records: list[SIMRecord] = []
        if self.path.is_file():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self._records.append(SIMRecord.from_dict(json.loads(line)))

    def append(self, record: SIMRecord) -> None:
        self._records.append(record)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record.to_dict(), ensure_ascii=False) + "\n")

    def count(self) -> int:
        return len(self._records)

    def retrieve(
        self,
        *,
        error_signature: str | None = None,
        family: str | None = None,
        top_k: int = 5,
    ) -> dict[str, list[SIMRecord]]:
        """Retrieve relevant positive fixes and failed attempts to inhibit repeated bad edits."""
        scored: list[tuple[int, int, SIMRecord]] = []
        for idx, rec in enumerate(self._records):
            score = 0
            if error_signature and rec.error_signature == error_signature:
                score += 4
            if family and rec.family == family:
                score += 2
            if error_signature and rec.error_signature != error_signature and family and rec.family != family:
                continue
            if rec.accepted:
                score += 1
            scored.append((score, idx, rec))
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        selected = [item[2] for item in scored[:top_k]]
        return {
            "positives": [r for r in selected if r.accepted and r.observed_delta > 0],
            "negatives": [r for r in selected if (not r.accepted) or r.observed_delta <= 0],
        }

    def should_inhibit(self, *, error_signature: str, rationale: str) -> bool:
        """True if an identical (error_signature, rationale) already failed or was rejected by audit."""
        norm = rationale.strip().lower()
        return any(
            rec.error_signature == error_signature
            and rec.rationale.strip().lower() == norm
            and ((not rec.accepted) or rec.observed_delta <= 0.0)
            for rec in self._records
        )
