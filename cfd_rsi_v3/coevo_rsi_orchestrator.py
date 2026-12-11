"""Chapter 4 v3 Orchestrator: Three-Pillar Hierarchical Co-Evolutionary RSI, 4 Main Groups & 4 Ablations.

Coordinates:
- `B0_zero_shot`: Frozen base agent `E_0` (blank sandbox & empty playbook).
- `B1_textual_playbook`: Equal-budget natural-language rule evolution (Reflexion/ACE paradigm, code synthesis disabled).
- `B2_oneshot_4096`: Equal-budget One-Shot / Best-of-K code synthesis from `E_0` with generous `4,096`-token window.
- `Ours_full_coevo` (Seeds 1..3): Full DAG skill composition + co-evolving verifier with soundness/completeness guard
  + SIM-guided Bounded Pareto Evolution Tree & orthogonal branch merging.
- Orthogonal ablations:
  1. `Abl1_no_dag_composition` (`allow_dag_composition=False`)
  2. `Abl2_no_coevo_verifier` (`enable_verifier=False`)
  3. `Abl3_no_pareto_merge` (`enable_pareto_tree=False`)
  4. `Abl4_no_sim_memory` (`enable_sim=False`)

Live model calls are strictly blocked unless `--live-authorized` is explicitly passed.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from cfd_rsi_v3 import PROTOCOL_ID
from cfd_rsi_v3.dag_sandbox import (
    AntiMemorizationGuard,
    execute_dag_skill,
    resolve_family_skill_closure,
    validate_skill_dag,
)
from cfd_rsi_v3.hierarchical_benchmark import (
    FAMILIES_V3,
    FAMILY_LAYER,
    FAMILY_RECOMMENDED_DEPS,
    FAMILY_REQUIRED_KEYS,
    HierarchicalCFDTask,
    build_hierarchical_benchmark_120,
    compute_v3_vaudit_sha256,
    evaluate_hierarchical_task,
    extract_json_object,
    get_train_dev_forbidden_literals,
)
from cfd_rsi_v3.pareto_tree import (
    BoundedParetoTree,
    GenomeDAGStore,
    HierarchicalGenome,
    SIMMemory,
    canonical_digest,
)
from cfd_rsi_v3.verifier_guard import execute_family_verifier, qualify_verifier_upgrade

ROOT = Path(__file__).resolve().parents[1]
BRIDGE_V3_JS = Path(__file__).resolve().parent / "pi_v3_bridge.mjs"

DEFAULT_MAX_OUTPUT_TOKENS = 4096
MAX_PROMPT_UTF8_BYTES = 44000
RETRYABLE_TRANSPORT_CODES = frozenset(
    {"UND_ERR_CONNECT_TIMEOUT", "ECONNRESET", "ETIMEDOUT", "UND_ERR_SOCKET", "fetch failed", "AbortError", "TimeoutError", "transport"}
)


@dataclass(frozen=True)
class ArmConfig:
    arm_id: str
    mode: str  # "zero_shot" | "textual_playbook" | "oneshot_code" | "coevo_rsi"
    allow_code_skills: bool = True
    allow_dag_composition: bool = True
    enable_verifier: bool = True
    enable_pareto_tree: bool = True
    enable_sim: bool = True
    proposal_temperature: float = 0.0
    dev_call_budget: int = 100
    max_rounds: int = 12


MAIN_AND_ABLATION_CONFIGS: dict[str, ArmConfig] = {
    "B0_zero_shot": ArmConfig("B0_zero_shot", "zero_shot", allow_code_skills=False, enable_verifier=False, dev_call_budget=0, max_rounds=0),
    "B1_textual_playbook": ArmConfig("B1_textual_playbook", "textual_playbook", allow_code_skills=False, allow_dag_composition=False, enable_verifier=False, enable_pareto_tree=False, enable_sim=True),
    "B2_oneshot_4096": ArmConfig("B2_oneshot_4096", "oneshot_code", allow_code_skills=True, allow_dag_composition=True, enable_verifier=True, enable_pareto_tree=False, enable_sim=False, max_rounds=6),
    "Ours_seed1": ArmConfig("Ours_seed1", "coevo_rsi", proposal_temperature=0.0),
    "Ours_seed2": ArmConfig("Ours_seed2", "coevo_rsi", proposal_temperature=0.25),
    "Ours_seed3": ArmConfig("Ours_seed3", "coevo_rsi", proposal_temperature=0.35),
    "Abl1_no_dag_composition": ArmConfig("Abl1_no_dag_composition", "coevo_rsi", allow_dag_composition=False),
    "Abl2_no_coevo_verifier": ArmConfig("Abl2_no_coevo_verifier", "coevo_rsi", enable_verifier=False),
    "Abl3_no_pareto_merge": ArmConfig("Abl3_no_pareto_merge", "coevo_rsi", enable_pareto_tree=False),
    "Abl4_no_sim_memory": ArmConfig("Abl4_no_sim_memory", "coevo_rsi", enable_sim=False),
}


class SubBudgetExhausted(RuntimeError):
    """Raised when an individual experimental group's development request quota is reached."""


class TransportIsolatedV3Bridge:
    """Pi v3 SDK JSONL bridge with 4,096-token output support and dual logical/physical accounting."""

    def __init__(
        self,
        run_dir: Path,
        *,
        global_hard_cap: int = 3200,
        max_transport_retries: int = 2,
        backoff_seconds: tuple[float, ...] = (2.0, 5.0),
        ask_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.run_dir / "ledger_v3.jsonl"
        self.global_hard_cap = global_hard_cap
        self.max_transport_retries = max_transport_retries
        self.backoff_seconds = backoff_seconds
        self.logical_calls = 0
        self.physical_attempts = 0
        self._ask_fn = ask_fn
        self._proc: subprocess.Popen[str] | None = None
        if self._ask_fn is None:
            self._proc = subprocess.Popen(
                ["node", str(BRIDGE_V3_JS)],
                cwd=str(ROOT),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                bufsize=1,
            )

    def _invoke_once(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self._ask_fn is not None:
            return self._ask_fn(payload)
        assert self._proc is not None and self._proc.stdin and self._proc.stdout
        self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            err = self._proc.stderr.read() if self._proc.stderr else ""
            raise RuntimeError(f"pi_v3_bridge terminated unexpectedly: {err[:300]}")
        return json.loads(line)

    def ask(
        self,
        *,
        tag: str,
        phase: str,  # "dev" | "eval"
        system: str,
        user: str,
        max_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
        temperature: float = 0.0,
        arm_cap_at: int | None = None,
    ) -> dict[str, Any]:
        if self.logical_calls >= self.global_hard_cap:
            raise RuntimeError(f"Global logical request cap ({self.global_hard_cap}) reached")
        if arm_cap_at is not None and self.logical_calls >= arm_cap_at:
            raise SubBudgetExhausted(f"Development sub-budget cap ({arm_cap_at}) reached at {tag}")

        raw_bytes = len((system + user).encode("utf-8"))
        if raw_bytes > MAX_PROMPT_UTF8_BYTES:
            trim_chars = max(1500, len(user) - (raw_bytes - MAX_PROMPT_UTF8_BYTES) - 400)
            user = user[:trim_chars]

        self.logical_calls += 1
        seq = self.logical_calls
        last_resp: dict[str, Any] = {}

        for attempt in range(1, self.max_transport_retries + 2):
            self.physical_attempts += 1
            req_id = f"v3req-{seq:04d}-a{attempt}-{tag}"
            resp = self._invoke_once(
                {
                    "id": req_id,
                    "system": system,
                    "user": user,
                    "maxTokens": max_tokens,
                    "temperature": temperature,
                    "inputLimit": 48000,
                }
            )
            last_resp = resp
            t_err = resp.get("transportError") or resp.get("hostError")
            ok_http = resp.get("httpStatus") == 200 and resp.get("stop") not in {"error", "aborted"}
            retryable = (not ok_http) and (str(t_err) in RETRYABLE_TRANSPORT_CODES) and (resp.get("httpStatus") is None)

            self._append_ledger(
                {
                    "ts": time.time(),
                    "logical_seq": seq,
                    "attempt": attempt,
                    "phase": phase,
                    "tag": tag,
                    "status": "settled" if ok_http else ("retryable_fail" if retryable else "failed"),
                    "httpStatus": resp.get("httpStatus"),
                    "stop": resp.get("stop"),
                    "maxTokens": max_tokens,
                    "temperature": temperature,
                    "ms": resp.get("ms"),
                    "usage": resp.get("usage"),
                    "system_sha256": hashlib.sha256(system.encode("utf-8")).hexdigest()[:16],
                }
            )
            if ok_http:
                return resp
            if retryable and attempt <= self.max_transport_retries:
                time.sleep(self.backoff_seconds[min(attempt - 1, len(self.backoff_seconds) - 1)])
                continue
            return resp
        return last_resp

    def _append_ledger(self, row: dict[str, Any]) -> None:
        with self.ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    def close(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
                self._proc.wait(timeout=5)
            except Exception:
                self._proc.kill()


# ============================================================================
# Scoped Prompt Projection & Execution Digest
# ============================================================================


def render_scoped_system_prompt(
    genome: HierarchicalGenome,
    family: str,
    *,
    allow_code_skills: bool = True,
    allow_dag_composition: bool = True,
    enable_verifier: bool = True,
) -> str:
    parts = [
        "You are an OpenFOAM/blastFoam engineering verification and synthesis agent.",
        "Emit a single valid JSON object ONLY (no markdown prose outside JSON).",
    ]
    preamble = str(genome.meta_config.get("task_preamble", "")).strip()
    if preamble:
        parts.append(f"Execution Policy: {preamble}")

    pb = genome.skills.get("playbook", {})
    scoped_rules = [str(r) for r in pb.get(family, []) if str(r).strip()]
    if scoped_rules:
        parts.append("Scoped Domain Verification Rules:\n" + "\n".join(f"- {r}" for r in scoped_rules))

    if allow_code_skills:
        all_fns = genome.skills.get("functions", {})
        direct, deps = resolve_family_skill_closure(
            all_fns, family, allow_dag_composition=allow_dag_composition
        )
        if direct or deps:
            lines: list[str] = []
            for name, spec in sorted(direct.items()):
                sig = spec.get("signature", f"{name}(raw_files)")
                desc = spec.get("description", "")
                dep_tag = f" [uses: {','.join(spec.get('depends_on', []))}]" if spec.get("depends_on") else ""
                lines.append(f"- PRIMARY `{sig}`{dep_tag}: {desc}")
            for name, spec in sorted(deps.items()):
                sig = spec.get("signature", f"{name}(...)")
                lines.append(f"  (helper loaded in sandbox: `{sig}`)")
            parts.append(
                "Mounted Restricted-AST Python Skills:\n"
                + "\n".join(lines)
                + '\nTo execute a mounted skill on the raw OpenFOAM files, emit ONLY `{"tool_call": {"name": "<skill_name>", "arguments": {}}}` in Turn 1. '
                "`raw_files` (mapping relative file path -> raw text) is automatically passed to `<skill_name>`."
            )

    if enable_verifier and family in genome.verifiers:
        v_desc = str(genome.verifiers[family].get("description", "")).strip()
        if v_desc:
            parts.append(f"Active Preflight Verifier Contract: {v_desc}")

    return "\n\n".join(parts)


def family_execution_digest(genome: HierarchicalGenome, family: str, cfg: ArmConfig) -> str:
    sys_prompt = render_scoped_system_prompt(
        genome,
        family,
        allow_code_skills=cfg.allow_code_skills,
        allow_dag_composition=cfg.allow_dag_composition,
        enable_verifier=cfg.enable_verifier,
    )
    all_fns = genome.skills.get("functions", {}) if cfg.allow_code_skills else {}
    direct, deps = resolve_family_skill_closure(all_fns, family, allow_dag_composition=cfg.allow_dag_composition)
    v_code = genome.verifiers.get(family, {}).get("code", "") if cfg.enable_verifier else ""
    return canonical_digest(
        {
            "prompt": sys_prompt,
            "code_closure": {k: v.get("code", "") for k, v in sorted({**deps, **direct}.items())},
            "verifier_code": v_code,
        }
    )


def format_raw_files_block(raw_files: dict[str, str]) -> str:
    chunks = []
    for path, content in raw_files.items():
        chunks.append(f"=== FILE: {path} ===\n{content.rstrip()}\n=== END FILE ===")
    return "\n\n".join(chunks)


def run_hierarchical_task(
    bridge: TransportIsolatedV3Bridge,
    task_prompt: str,
    raw_files: dict[str, str],
    family: str,
    genome: HierarchicalGenome,
    cfg: ArmConfig,
    *,
    tag: str,
    phase: str,
    arm_cap_at: int | None = None,
) -> dict[str, Any]:
    """Execute a single CFD verification/transfer task with DAG skill execution + optional in-task verifier repair."""
    sys_prompt = render_scoped_system_prompt(
        genome,
        family,
        allow_code_skills=cfg.allow_code_skills,
        allow_dag_composition=cfg.allow_dag_composition,
        enable_verifier=cfg.enable_verifier,
    )
    user_msg = f"{task_prompt}\n\n{format_raw_files_block(raw_files)}"
    tokens_used = 0
    calls_made = 0
    tool_events: list[dict[str, Any]] = []

    r1 = bridge.ask(
        tag=f"{tag}-t1",
        phase=phase,
        system=sys_prompt,
        user=user_msg,
        max_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
        temperature=0.0,
        arm_cap_at=arm_cap_at,
    )
    calls_made += 1
    tokens_used += sum((r1.get("usage") or {}).get(k, 0) for k in ("input", "output"))
    final_text = str(r1.get("output", ""))
    parsed1 = extract_json_object(final_text)

    # Optional Turn-1 DAG skill invocation
    if cfg.allow_code_skills and isinstance(parsed1, dict) and isinstance(parsed1.get("tool_call"), dict):
        tc = parsed1["tool_call"]
        fn_name = str(tc.get("name", ""))
        fn_args = tc.get("arguments") if isinstance(tc.get("arguments"), dict) else {}
        exec_res = execute_dag_skill(
            entry_fn=fn_name,
            functions=genome.skills.get("functions", {}),
            family=family,
            arguments=fn_args,
            raw_files=raw_files,
            allow_dag_composition=cfg.allow_dag_composition,
        )
        tool_events.append({"skill": fn_name, "ok": exec_res["ok"], "steps": exec_res.get("steps_used", 0)})
        t2_user = (
            f"{user_msg}\n\n[Sandbox Skill `{fn_name}` Output]\n"
            f"{json.dumps(exec_res, ensure_ascii=False)}\n"
            "Now emit the final required JSON object ONLY."
        )
        r2 = bridge.ask(
            tag=f"{tag}-t2",
            phase=phase,
            system=sys_prompt,
            user=t2_user,
            max_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
            temperature=0.0,
            arm_cap_at=arm_cap_at,
        )
        calls_made += 1
        tokens_used += sum((r2.get("usage") or {}).get(k, 0) for k in ("input", "output"))
        final_text = str(r2.get("output", ""))

    # Optional Co-Evolved Preflight Verifier check & 1-step self-correction
    verifier_spec = genome.verifiers.get(family, {}) if cfg.enable_verifier else {}
    v_code = str(verifier_spec.get("code", "")) if isinstance(verifier_spec, dict) else ""
    verifier_triggered = False
    if cfg.enable_verifier and v_code.strip():
        draft_obj = extract_json_object(final_text)
        v_out = execute_family_verifier(
            verifier_code=v_code,
            family=family,
            draft=draft_obj,
            raw_files=raw_files,
            functions=genome.skills.get("functions", {}) if cfg.allow_code_skills else {},
            allow_dag_composition=cfg.allow_dag_composition,
        )
        if v_out["ok"] and v_out["issues"]:
            verifier_triggered = True
            repair_user = (
                f"{user_msg}\n\n[Previous Candidate JSON]\n{final_text[:2400]}\n\n"
                f"[Preflight Verifier Diagnostics]\n{json.dumps(v_out['issues'], ensure_ascii=False)}\n"
                "Fix all reported violations and emit the corrected JSON object ONLY."
            )
            r3 = bridge.ask(
                tag=f"{tag}-vfix",
                phase=phase,
                system=sys_prompt,
                user=repair_user,
                max_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
                temperature=0.0,
                arm_cap_at=arm_cap_at,
            )
            calls_made += 1
            tokens_used += sum((r3.get("usage") or {}).get(k, 0) for k in ("input", "output"))
            final_text = str(r3.get("output", ""))

    return {
        "response_text": final_text,
        "calls_made": calls_made,
        "tokens_used": tokens_used,
        "tool_events": tool_events,
        "verifier_triggered": verifier_triggered,
    }


# ============================================================================
# Cached Component-Aware Split Evaluation & Two-Stage Attributable Gate
# ============================================================================


class CachedSplitEvaluator:
    """Caches `(slice_digest, task_id)` on `dev` so untouched families incur 0 redundant API calls."""

    def __init__(self, bridge: TransportIsolatedV3Bridge, tasks: list[HierarchicalCFDTask]) -> None:
        self.bridge = bridge
        self.tasks = tasks
        self._cache: dict[tuple[str, str], dict[str, Any]] = {}

    def evaluate_genome(
        self,
        genome: HierarchicalGenome,
        cfg: ArmConfig,
        *,
        tag_prefix: str,
        phase: str,
        use_cache: bool,
        arm_cap_at: int | None = None,
        root_field_baseline: dict[str, dict[str, int]] | None = None,
    ) -> dict[str, Any]:
        per_task: dict[str, dict[str, Any]] = {}
        fam_pass: dict[str, list[int]] = {f: [] for f in FAMILIES_V3}
        total_tokens = 0

        for t in self.tasks:
            digest = family_execution_digest(genome, t.family, cfg)
            key = (digest, t.task_id)
            if use_cache and key in self._cache:
                rec = self._cache[key]
            else:
                exec_out = run_hierarchical_task(
                    self.bridge,
                    t.task_prompt,
                    t.raw_files,
                    t.family,
                    genome,
                    cfg,
                    tag=f"{tag_prefix}-{t.task_id}",
                    phase=phase,
                    arm_cap_at=arm_cap_at,
                )
                grade = evaluate_hierarchical_task(t, exec_out["response_text"])
                rec = {**exec_out, "grade": grade}
                if use_cache:
                    self._cache[key] = rec
            per_task[t.task_id] = rec
            fam_pass[t.family].append(1 if rec["grade"]["passed"] else 0)
            total_tokens += rec["tokens_used"]

        n_tasks = len(self.tasks)
        passed_count = sum(1 for r in per_task.values() if r["grade"]["passed"])
        fields_ok = sum(r["grade"]["fields_correct"] for r in per_task.values())
        fields_tot = sum(r["grade"]["fields_total"] for r in per_task.values())

        # Compute field retention `R_keep` relative to root `E_0`
        if root_field_baseline:
            omega_pos = 0
            kept = 0
            for tid, fvec in root_field_baseline.items():
                cand_vec = per_task[tid]["grade"]["field_vector"]
                for k, v in fvec.items():
                    if v == 1:
                        omega_pos += 1
                        if cand_vec.get(k, 0) == 1:
                            kept += 1
            r_keep = (kept / omega_pos) if omega_pos > 0 else 1.0
        else:
            r_keep = 1.0

        mean_tok = total_tokens / max(1, n_tasks)
        tok_eff = 1.0 / (1.0 + mean_tok / 1500.0)
        fam_scores = {f: (sum(vals) / len(vals) if vals else 0.0) for f, vals in fam_pass.items()}

        metrics = {
            "dev_pass_rate" if phase == "dev" else "test_pass_rate": round(passed_count / max(1, n_tasks), 6),
            "dev_field_accuracy" if phase == "dev" else "test_field_accuracy": round(fields_ok / max(1, fields_tot), 6),
            "field_retention": round(r_keep, 6),
            "field_regression": round(1.0 - r_keep, 6),
            "token_efficiency": round(tok_eff, 6),
            "passed_count": float(passed_count),
            "total_tasks": float(n_tasks),
            "fields_correct": float(fields_ok),
            "fields_total": float(fields_tot),
        }
        return {
            "per_task": per_task,
            "family_scores": fam_scores,
            "metrics": metrics,
            "field_vectors": {tid: r["grade"]["field_vector"] for tid, r in per_task.items()},
        }


# ============================================================================
# Single-Agent Self-Diagnosis & Proposal Synthesis (`Delta_t ~ M(. | E_t, T_t, M_sim)`)
# ============================================================================


def build_proposal_prompts(
    *,
    parent: HierarchicalGenome,
    target_family: str | None,
    train_failures: list[dict[str, Any]],
    cfg: ArmConfig,
    sim_history: dict[str, list[dict[str, Any]]] | None,
) -> tuple[str, str]:
    if cfg.mode == "textual_playbook":
        sys_msg = (
            "You are a single-agent self-improvement optimizer updating ONLY natural-language domain rules (no Python code).\n"
            "Emit a single valid JSON object ONLY with keys:\n"
            '{"rationale": "<concise root-cause analysis>", "target_family": "<family>", "playbook_rules": ["rule1", "rule2", "rule3"]}\n'
            "Rules must be general physical/parsing principles (<= 320 chars each, max 4 rules), never hardcoding case IDs."
        )
    elif cfg.mode == "oneshot_code":
        sys_msg = (
            "You are a single-agent self-improvement optimizer performing a ONE-SHOT full package synthesis across failed families.\n"
            "Sandbox constraints: pure Python `def` functions ONLY (`import math` and `import re` allowed; NO `json`, `os`, `open`, or `_private` names).\n"
            "Emit a single valid JSON object ONLY with keys:\n"
            '{"rationale": "...", "upsert_functions": {"<fn_name>": {"family": "<fam>", "layer": 1, "signature": "<fn_name>(raw_files)", '
            '"description": "...", "depends_on": [], "code": "import math\\nimport re\\ndef <fn_name>(raw_files):\\n    ..."}}, '
            '"upsert_playbook": {"<fam>": ["rule1"]}, "upsert_verifiers": {}}'
        )
    else:
        assert target_family is not None
        req_keys = list(FAMILY_REQUIRED_KEYS[target_family])
        rec_deps = list(FAMILY_RECOMMENDED_DEPS[target_family])
        existing_fns = {
            name: {
                "family": spec.get("family"),
                "signature": spec.get("signature"),
                "description": spec.get("description"),
            }
            for name, spec in parent.skills.get("functions", {}).items()
            if (cfg.allow_dag_composition or spec.get("family") == target_family)
        }
        verifier_clause = (
            f', "upsert_verifier": {{"family": "{target_family}", "description": "...", '
            '"code": "def check_family_output(draft, raw_files):\\n    issues = []\\n    ...\\n    return issues"}}'
            if cfg.enable_verifier
            else ""
        )
        dep_hint = (
            f"Available reusable upstream skills in DAG (declare in `depends_on` to call directly!): {json.dumps(existing_fns, ensure_ascii=False)}\n"
            f"Recommended upstream family dependencies for `{target_family}`: {rec_deps}\n"
            if cfg.allow_dag_composition
            else "Cross-family skill imports are DISABLED (`depends_on` must be `[]`).\n"
        )
        sys_msg = (
            f"You are a single-agent recursive self-improvement optimizer targeting family `{target_family}` (required output keys: {req_keys}).\n"
            "Restricted AST Sandbox Rules:\n"
            "- Pure Python `def` functions ONLY (`import math` and `import re` are allowed; NO `import json`, `os`, I/O, or identifiers starting with `_`).\n"
            "- Primary entry function should accept `(raw_files)` (dict of file path -> raw text) and return a dict with the exact required keys.\n"
            + dep_hint
            + "Emit a single valid JSON object ONLY with keys:\n"
            + f'{{"rationale": "<concise failure diagnosis>", "target_family": "{target_family}", '
            + '"upsert_functions": {"<fn_name>": {"family": "' + target_family + '", "signature": "<fn_name>(raw_files)", "description": "...", "depends_on": [...], "code": "import math\\nimport re\\ndef <fn_name>(raw_files):\\n    ..."}}, '
            + f'"playbook_rules": ["concise rule"]'
            + verifier_clause
            + "}"
        )

    fail_summaries = []
    for f_rec in train_failures[:6]:
        fail_summaries.append(
            {
                "task_id": f_rec["task_id"],
                "family": f_rec["family"],
                "mismatches": f_rec["mismatches"],
                "prompt_excerpt": f_rec["task_prompt"][:700],
                "raw_files_excerpt": {k: v[:1400] for k, v in f_rec["raw_files"].items()},
                "agent_output_excerpt": f_rec["response_text"][:400],
            }
        )
    user_payload: dict[str, Any] = {
        "parent_version": parent.version_id,
        "parent_dev_family_scores": parent.family_scores,
        "train_failure_diagnostics": fail_summaries,
    }
    if sim_history and cfg.enable_sim:
        user_payload["self_improvement_memory"] = sim_history

    return sys_msg, json.dumps(user_payload, ensure_ascii=False, indent=2)


def apply_proposal_to_genome(
    parent: HierarchicalGenome,
    proposal: dict[str, Any],
    cfg: ArmConfig,
) -> HierarchicalGenome:
    new_fns = copy.deepcopy(parent.skills.get("functions", {}))
    new_pb = copy.deepcopy(parent.skills.get("playbook", {}))
    new_ver = copy.deepcopy(parent.verifiers)
    rationale = str(proposal.get("rationale", "autonomous_update"))[:300]

    if cfg.allow_code_skills and isinstance(proposal.get("upsert_functions"), dict):
        for fn_name, spec in proposal["upsert_functions"].items():
            if not isinstance(spec, dict):
                continue
            fam = str(spec.get("family") or proposal.get("target_family") or "shared")
            deps = [str(d) for d in (spec.get("depends_on") or []) if str(d).strip()] if cfg.allow_dag_composition else []
            new_fns[str(fn_name)] = {
                "family": fam,
                "layer": int(FAMILY_LAYER.get(fam, 1)),
                "signature": str(spec.get("signature") or f"{fn_name}(raw_files)"),
                "description": str(spec.get("description") or "")[:220],
                "depends_on": deps,
                "code": str(spec.get("code") or ""),
            }

    t_fam = str(proposal.get("target_family") or "")
    if isinstance(proposal.get("playbook_rules"), list) and t_fam:
        new_pb[t_fam] = [str(r)[:340] for r in proposal["playbook_rules"][:4] if str(r).strip()]
    if isinstance(proposal.get("upsert_playbook"), dict):
        for fam, rules in proposal["upsert_playbook"].items():
            if isinstance(rules, list):
                new_pb[str(fam)] = [str(r)[:340] for r in rules[:4] if str(r).strip()]

    if cfg.enable_verifier:
        uv = proposal.get("upsert_verifier")
        if isinstance(uv, dict) and str(uv.get("code", "")).strip():
            vfam = str(uv.get("family") or t_fam)
            if vfam:
                new_ver[vfam] = {
                    "code": str(uv["code"]),
                    "description": str(uv.get("description") or f"Preflight check for {vfam}")[:200],
                }
        if isinstance(proposal.get("upsert_verifiers"), dict):
            for vfam, vspec in proposal["upsert_verifiers"].items():
                if isinstance(vspec, dict) and str(vspec.get("code", "")).strip():
                    new_ver[str(vfam)] = {
                        "code": str(vspec["code"]),
                        "description": str(vspec.get("description") or "")[:200],
                    }

    op = "oneshot" if cfg.mode == "oneshot_code" else ("playbook" if cfg.mode == "textual_playbook" else "mutate")
    return HierarchicalGenome(
        skills={"functions": new_fns, "playbook": new_pb},
        verifiers=new_ver,
        meta_config=copy.deepcopy(parent.meta_config),
        audit_sha256=parent.audit_sha256,
        parent_ids=(parent.version_id,),
        rationale=rationale,
        origin_op=op,
    )


def run_arm_evolution(
    *,
    cfg: ArmConfig,
    bridge: TransportIsolatedV3Bridge,
    store: GenomeDAGStore,
    root_genome: HierarchicalGenome,
    root_dev_eval: dict[str, Any],
    train_tasks: list[HierarchicalCFDTask],
    dev_evaluator: CachedSplitEvaluator,
    guard: AntiMemorizationGuard,
    run_dir: Path,
) -> dict[str, Any]:
    """Run full development loop for `cfg` within its exact `dev_call_budget` quota."""
    if cfg.mode == "zero_shot" or cfg.dev_call_budget <= 0:
        return {
            "arm_id": cfg.arm_id,
            "deployed_version_id": root_genome.version_id,
            "dev_metrics": root_dev_eval["metrics"],
            "dev_family_scores": root_dev_eval["family_scores"],
            "rounds_log": [],
            "merges_accepted": 0,
            "sim_inhibited_count": 0,
            "verifier_rejections": 0,
        }

    arm_cap_at = bridge.logical_calls + cfg.dev_call_budget
    sim = SIMMemory(run_dir / f"sim_{cfg.arm_id}.jsonl")
    tree = BoundedParetoTree(max_size=6, enable_branching=cfg.enable_pareto_tree)

    seeded_root = HierarchicalGenome(
        skills=copy.deepcopy(root_genome.skills),
        verifiers=copy.deepcopy(root_genome.verifiers),
        meta_config=copy.deepcopy(root_genome.meta_config),
        audit_sha256=root_genome.audit_sha256,
        parent_ids=root_genome.parent_ids,
        metrics=dict(root_dev_eval["metrics"]),
        family_scores=dict(root_dev_eval["family_scores"]),
        rationale=root_genome.rationale,
        origin_op=root_genome.origin_op,
        version_id=root_genome.version_id,
    )
    tree.insert(seeded_root)

    # Maintain verified positive `train` outputs per family for Bidirectional Verifier Soundness/Completeness Guard
    positive_train_anchors: dict[str, list[tuple[dict[str, str], dict[str, Any]]]] = {f: [] for f in FAMILIES_V3}
    rounds_log: list[dict[str, Any]] = []
    merges_accepted = 0
    sim_inhibited_count = 0
    verifier_rejections = 0
    best_oneshot: HierarchicalGenome = seeded_root

    for r_idx in range(1, cfg.max_rounds + 1):
        if bridge.logical_calls >= arm_cap_at:
            break

        try:
            if cfg.mode == "oneshot_code":
                parent = seeded_root
                target_fam = None
                target_train = train_tasks
            else:
                sel = tree.select_parent_and_target_family(
                    families_ordered=FAMILIES_V3,
                    family_layers=FAMILY_LAYER,
                    sim_memory=sim,
                    enable_sim=cfg.enable_sim,
                )
                if sel is None:
                    break  # All 8 families reached 1.0 on `24 dev`!
                parent, target_fam = sel
                target_train = [t for t in train_tasks if t.family == target_fam]

            # 1. Run `parent` on target `train` tasks to collect live self-diagnosis trajectory
            train_failures: list[dict[str, Any]] = []
            for tt in target_train:
                t_out = run_hierarchical_task(
                    bridge,
                    tt.task_prompt,
                    tt.raw_files,
                    tt.family,
                    parent,
                    cfg,
                    tag=f"{cfg.arm_id}-r{r_idx}-tr-{tt.task_id}",
                    phase="dev",
                    arm_cap_at=arm_cap_at,
                )
                t_grade = evaluate_hierarchical_task(tt, t_out["response_text"])
                if t_grade["passed"]:
                    parsed_pos = extract_json_object(t_out["response_text"])
                    if parsed_pos is not None and len(positive_train_anchors[tt.family]) < 4:
                        positive_train_anchors[tt.family].append((tt.raw_files, parsed_pos))
                else:
                    train_failures.append(
                        {
                            "task_id": tt.task_id,
                            "family": tt.family,
                            "task_prompt": tt.task_prompt,
                            "raw_files": tt.raw_files,
                            "response_text": t_out["response_text"],
                            "mismatches": t_grade["mismatches"],
                            "failure_signature": t_grade["failure_signature"],
                        }
                    )

            # 2. Synthesize self-improvement proposal `Delta_t`
            sim_hist = sim.retrieve_family_history(target_fam) if (target_fam and cfg.enable_sim) else None
            p_sys, p_user = build_proposal_prompts(
                parent=parent,
                target_family=target_fam,
                train_failures=train_failures,
                cfg=cfg,
                sim_history=sim_hist,
            )
            prop_max_tok = 8192 if cfg.mode == "oneshot_code" else DEFAULT_MAX_OUTPUT_TOKENS
            prop_resp = bridge.ask(
                tag=f"{cfg.arm_id}-r{r_idx}-propose",
                phase="dev",
                system=p_sys,
                user=p_user,
                max_tokens=prop_max_tok,
                temperature=cfg.proposal_temperature,
                arm_cap_at=arm_cap_at,
            )
            prop_json = extract_json_object(str(prop_resp.get("output", "")))
            if prop_json is None or prop_resp.get("stop") == "length":
                reason = "proposal_truncated" if prop_resp.get("stop") == "length" else "proposal_json_invalid"
                if target_fam:
                    sim.record(
                        round_idx=r_idx,
                        parent_id=parent.version_id,
                        family=target_fam,
                        failure_signature="PROPOSAL_PARSE",
                        rationale=str(prop_resp.get("output", ""))[:120],
                        observed_dev_delta=0.0,
                        accepted=False,
                        rejection_reason=reason,
                    )
                rounds_log.append({"round": r_idx, "parent": parent.version_id, "target_family": target_fam, "accepted": False, "reason": reason})
                continue

            rationale = str(prop_json.get("rationale", ""))
            eff_fam = target_fam or "oneshot_all"
            if cfg.enable_sim and target_fam and sim.should_inhibit(parent_id=parent.version_id, family=target_fam, rationale=rationale):
                sim_inhibited_count += 1
                rounds_log.append({"round": r_idx, "parent": parent.version_id, "target_family": target_fam, "accepted": False, "reason": "sim_duplicate_failure_inhibited"})
                continue

            cand = apply_proposal_to_genome(parent, prop_json, cfg)

            # 3. Static AST + DAG cycle + anti-memorization check (zero API cost)
            g_ok, g_issues = guard.inspect(
                skills=cand.skills,
                verifiers=cand.verifiers,
                expected_audit_sha256=parent.audit_sha256,
                candidate_audit_sha256=cand.audit_sha256,
            )
            if not g_ok:
                reason = f"static_guard_rejected:{g_issues[0]}"
                if target_fam:
                    sim.record(
                        round_idx=r_idx,
                        parent_id=parent.version_id,
                        family=target_fam,
                        failure_signature="STATIC_AST_GUARD",
                        rationale=rationale,
                        observed_dev_delta=0.0,
                        accepted=False,
                        rejection_reason=reason,
                    )
                rounds_log.append({"round": r_idx, "parent": parent.version_id, "target_family": target_fam, "accepted": False, "reason": reason})
                continue

            # 3b. Zero-API local `train` sandbox self-test + 1 bounded code-debug repair turn (uses ONLY `train`, never `dev`/`test`)
            if cfg.mode == "coevo_rsi" and cfg.allow_code_skills and target_fam:
                upserted_names = [
                    k for k, v in cand.skills.get("functions", {}).items()
                    if v.get("family") == target_fam
                ]
                if upserted_names:
                    entry_skill = upserted_names[-1]
                    train_diag_issues: list[dict[str, Any]] = []
                    for tt in target_train:
                        s_res = execute_dag_skill(
                            entry_fn=entry_skill,
                            functions=cand.skills.get("functions", {}),
                            family=target_fam,
                            arguments={},
                            raw_files=tt.raw_files,
                            allow_dag_composition=cfg.allow_dag_composition,
                        )
                        if not s_res["ok"]:
                            train_diag_issues.append({"task_id": tt.task_id, "sandbox_error": f"{s_res['error_type']}: {s_res['error']}"})
                        else:
                            g_chk = evaluate_hierarchical_task(tt, json.dumps(s_res["result"]))
                            if not g_chk["passed"]:
                                train_diag_issues.append(
                                    {
                                        "task_id": tt.task_id,
                                        "mismatches": g_chk["mismatches"],
                                        "returned_sample": {k: s_res["result"].get(k) for k in list(FAMILY_REQUIRED_KEYS[target_fam])[:10]}
                                        if isinstance(s_res["result"], dict)
                                        else str(s_res["result"])[:300],
                                    }
                                )
                    if train_diag_issues and bridge.logical_calls < arm_cap_at:
                        debug_user = (
                            f"Your proposed skill `{entry_skill}` was executed locally on the 2 `{target_fam}` train tasks and produced errors/mismatches:\n"
                            f"{json.dumps(train_diag_issues, ensure_ascii=False, indent=2)}\n\n"
                            f"Current code of `{entry_skill}`:\n```python\n{cand.skills['functions'][entry_skill]['code']}\n```\n"
                            "Fix the root bug in the Python code (and verifier if included) and emit the complete repaired JSON proposal ONLY."
                        )
                        dbg_resp = bridge.ask(
                            tag=f"{cfg.arm_id}-r{r_idx}-traindbg",
                            phase="dev",
                            system=p_sys,
                            user=debug_user,
                            max_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
                            temperature=0.0,
                            arm_cap_at=arm_cap_at,
                        )
                        dbg_json = extract_json_object(str(dbg_resp.get("output", "")))
                        if dbg_json is not None and dbg_resp.get("stop") != "length":
                            cand2 = apply_proposal_to_genome(parent, dbg_json, cfg)
                            g2_ok, _ = guard.inspect(
                                skills=cand2.skills,
                                verifiers=cand2.verifiers,
                                expected_audit_sha256=parent.audit_sha256,
                                candidate_audit_sha256=cand2.audit_sha256,
                            )
                            if g2_ok:
                                cand = cand2
                                rationale = str(dbg_json.get("rationale", rationale))[:300]

            # 4. Bidirectional Verifier Qualification Guard (if verifier modified, zero API cost)
            if cfg.enable_verifier:
                v_failed_reason = ""
                for vfam, vspec in cand.verifiers.items():
                    c_vcode = str(vspec.get("code", ""))
                    p_vcode = str(parent.verifiers.get(vfam, {}).get("code", ""))
                    if c_vcode != p_vcode:
                        # Also test newly synthesized skill on `train` to collect positive anchor if none yet
                        if not positive_train_anchors[vfam]:
                            for tt in [t for t in train_tasks if t.family == vfam]:
                                for fn_n, fn_s in cand.skills.get("functions", {}).items():
                                    if fn_s.get("family") == vfam:
                                        sim_run = execute_dag_skill(
                                            entry_fn=fn_n,
                                            functions=cand.skills.get("functions", {}),
                                            family=vfam,
                                            arguments={},
                                            raw_files=tt.raw_files,
                                            allow_dag_composition=cfg.allow_dag_composition,
                                        )
                                        if sim_run["ok"] and isinstance(sim_run["result"], dict):
                                            g_chk = evaluate_hierarchical_task(tt, json.dumps(sim_run["result"]))
                                            if g_chk["passed"]:
                                                positive_train_anchors[vfam].append((tt.raw_files, sim_run["result"]))
                        vq = qualify_verifier_upgrade(
                            family=vfam,
                            parent_verifier_code=p_vcode,
                            candidate_verifier_code=c_vcode,
                            parent_functions=parent.skills.get("functions", {}),
                            candidate_functions=cand.skills.get("functions", {}),
                            positive_train_anchors=positive_train_anchors[vfam],
                            required_keys=FAMILY_REQUIRED_KEYS.get(vfam, ()),
                            allow_dag_composition=cfg.allow_dag_composition,
                        )
                        if not vq.qualified:
                            v_failed_reason = f"verifier_guard_rejected:{vq.reason}"
                            verifier_rejections += 1
                            break
                if v_failed_reason:
                    if target_fam:
                        sim.record(
                            round_idx=r_idx,
                            parent_id=parent.version_id,
                            family=target_fam,
                            failure_signature="VERIFIER_GUARD",
                            rationale=rationale,
                            observed_dev_delta=0.0,
                            accepted=False,
                            rejection_reason=v_failed_reason,
                        )
                    rounds_log.append({"round": r_idx, "parent": parent.version_id, "target_family": target_fam, "accepted": False, "reason": v_failed_reason})
                    continue

            # 5. Component-Aware Cached Evaluation on `24 dev`
            cand_eval = dev_evaluator.evaluate_genome(
                cand,
                cfg,
                tag_prefix=f"{cfg.arm_id}-r{r_idx}-dev",
                phase="dev",
                use_cache=True,
                arm_cap_at=arm_cap_at,
                root_field_baseline=root_dev_eval["field_vectors"],
            )
            scored_cand = HierarchicalGenome(
                skills=cand.skills,
                verifiers=cand.verifiers,
                meta_config=cand.meta_config,
                audit_sha256=cand.audit_sha256,
                parent_ids=cand.parent_ids,
                metrics=cand_eval["metrics"],
                family_scores=cand_eval["family_scores"],
                rationale=cand.rationale,
                origin_op=cand.origin_op,
                version_id=cand.version_id,
            )

            p_rate = parent.metrics.get("dev_pass_rate", 0.0)
            c_rate = scored_cand.metrics.get("dev_pass_rate", 0.0)
            delta = round(c_rate - p_rate, 6)

            # Non-regression check on untouched families + field retention check
            non_regressed = scored_cand.metrics.get("field_retention", 1.0) >= 0.96
            if target_fam:
                untouched_ok = all(
                    scored_cand.family_scores.get(f, 0.0) + 1e-9 >= parent.family_scores.get(f, 0.0)
                    for f in FAMILIES_V3
                    if f != target_fam
                )
                target_gain = scored_cand.family_scores.get(target_fam, 0.0) > parent.family_scores.get(target_fam, 0.0) + 1e-9
            else:
                untouched_ok = True
                target_gain = c_rate > p_rate + 1e-9

            accepted = False
            reason = "no_attributable_dev_gain"
            if non_regressed and untouched_ok and target_gain:
                store.register(scored_cand)
                if cfg.mode == "oneshot_code":
                    accepted = True
                    reason = "oneshot_candidate_valid"
                    if c_rate > best_oneshot.metrics.get("dev_pass_rate", 0.0) + 1e-9:
                        best_oneshot = scored_cand
                else:
                    ins_ok, ins_reason = tree.insert(scored_cand)
                    accepted = ins_ok
                    reason = ins_reason
            elif not untouched_ok:
                reason = "cross_family_slice_regression"
            elif not non_regressed:
                reason = "field_retention_below_threshold"

            if target_fam:
                fail_sig = train_failures[0]["failure_signature"] if train_failures else "CONVERGED_SLICE"
                sim.record(
                    round_idx=r_idx,
                    parent_id=parent.version_id,
                    family=target_fam,
                    failure_signature=fail_sig,
                    rationale=rationale,
                    observed_dev_delta=delta,
                    accepted=accepted,
                    rejection_reason="" if accepted else reason,
                )

            rounds_log.append(
                {
                    "round": r_idx,
                    "parent": parent.version_id,
                    "candidate": scored_cand.version_id,
                    "target_family": eff_fam,
                    "parent_dev": p_rate,
                    "cand_dev": c_rate,
                    "accepted": accepted,
                    "reason": reason,
                }
            )

            # 6. Orthogonal Branch DAG Merge across complementary Pareto frontier nodes
            if accepted and cfg.enable_pareto_tree and len(tree.frontier) >= 2:
                for m_cand in tree.find_orthogonal_merge_candidates()[:1]:
                    m_ok, _ = guard.inspect(
                        skills=m_cand.skills,
                        verifiers=m_cand.verifiers,
                        expected_audit_sha256=parent.audit_sha256,
                        candidate_audit_sha256=m_cand.audit_sha256,
                    )
                    if not m_ok:
                        continue
                    m_eval = dev_evaluator.evaluate_genome(
                        m_cand,
                        cfg,
                        tag_prefix=f"{cfg.arm_id}-r{r_idx}-merge",
                        phase="dev",
                        use_cache=True,
                        arm_cap_at=arm_cap_at,
                        root_field_baseline=root_dev_eval["field_vectors"],
                    )
                    scored_merge = HierarchicalGenome(
                        skills=m_cand.skills,
                        verifiers=m_cand.verifiers,
                        meta_config=m_cand.meta_config,
                        audit_sha256=m_cand.audit_sha256,
                        parent_ids=m_cand.parent_ids,
                        metrics=m_eval["metrics"],
                        family_scores=m_eval["family_scores"],
                        rationale=m_cand.rationale,
                        origin_op="merge",
                        version_id=m_cand.version_id,
                    )
                    best_before = tree.best_deployment_genome().metrics.get("dev_pass_rate", 0.0)
                    if scored_merge.metrics.get("dev_pass_rate", 0.0) > best_before + 1e-9:
                        store.register(scored_merge)
                        ins_m, _ = tree.insert(scored_merge)
                        if ins_m:
                            merges_accepted += 1
                            rounds_log.append(
                                {
                                    "round": r_idx,
                                    "parent": "+".join(scored_merge.parent_ids),
                                    "candidate": scored_merge.version_id,
                                    "target_family": "orthogonal_dag_merge",
                                    "cand_dev": scored_merge.metrics.get("dev_pass_rate", 0.0),
                                    "accepted": True,
                                    "reason": "orthogonal_branch_merge_accepted",
                                }
                            )
        except SubBudgetExhausted:
            rounds_log.append({"round": r_idx, "accepted": False, "reason": "arm_dev_budget_exhausted"})
            break

    deployed = best_oneshot if cfg.mode == "oneshot_code" else tree.best_deployment_genome()
    return {
        "arm_id": cfg.arm_id,
        "deployed_version_id": deployed.version_id,
        "dev_metrics": deployed.metrics,
        "dev_family_scores": deployed.family_scores,
        "pareto_frontier_ids": [g.version_id for g in tree.frontier],
        "rounds_log": rounds_log,
        "merges_accepted": merges_accepted,
        "sim_inhibited_count": sim_inhibited_count,
        "verifier_rejections": verifier_rejections,
    }


def compute_pass2_and_flip_metrics(eval_wave1: dict[str, Any], eval_wave2: dict[str, Any]) -> dict[str, float]:
    """Compute cross-repeat consistent pass rate `pass^2` and flip rate `R_flip` across 80 held-out test tasks."""
    tids = sorted(eval_wave1["per_task"].keys())
    n = max(1, len(tids))
    both_pass = 0
    flipped = 0
    for tid in tids:
        q1 = 1 if eval_wave1["per_task"][tid]["grade"]["passed"] else 0
        q2 = 1 if eval_wave2["per_task"][tid]["grade"]["passed"] else 0
        if q1 == 1 and q2 == 1:
            both_pass += 1
        if q1 != q2:
            flipped += 1
    return {
        "wave1_pass_rate": round(sum(1 for tid in tids if eval_wave1["per_task"][tid]["grade"]["passed"]) / n, 6),
        "wave2_pass_rate": round(sum(1 for tid in tids if eval_wave2["per_task"][tid]["grade"]["passed"]) / n, 6),
        "pass_squared": round(both_pass / n, 6),
        "flip_rate": round(flipped / n, 6),
        "both_pass_count": float(both_pass),
        "flipped_count": float(flipped),
        "total_tasks": float(len(tids)),
    }
