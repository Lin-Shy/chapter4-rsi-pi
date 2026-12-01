"""Chapter 4 Plan A Orchestrator (v2): Autonomous AST Sandbox Skill & Preflight Co-Evolution.

Upgrades over diagnostic batch `ch4-autonomous-ast-rsi-v1` (while keeping `V_audit` SHA-256 and
all 10 `val` + 10 `test` tasks 100% identical):
1. Family-scoped skill & playbook isolation (`render_task_system_prompt(genome, task.family)`):
   eliminates cross-family RSEA *context distraction* on untooled slices.
2. Component-impact Stage-2 non-regression verification (`slice_execution_digest`):
   re-evaluates non-target slices only when their effective prompt/tool/preflight state changed,
   preserving exact task-level non-regression without wasting calls on byte-identical slices.
3. Explicit `stop == 'length'` truncation & top-level schema check (`extract_proposal_json`),
   1-family-per-round incremental synthesis in `Arm-2`, and full disk archiving of all proposed
   candidate genomes (`candidates/*.json`).

Strictly zero dependency on researcher-prewritten domain calculation functions.
Live model execution requires explicit `--live-authorized`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cfd_rsi.archive_gate import ParetoArchive
from cfd_rsi.ast_sandbox import (
    AuditSandboxGuard,
    execute_preflight_code,
    execute_sandbox_function,
)
from cfd_rsi.autonomous_benchmark import (
    FAMILIES,
    AutonomousCFDTask,
    build_autonomous_benchmark_25,
    compute_autonomous_vaudit_sha256,
    evaluate_autonomous_task,
    extract_json_object,
    get_dev_forbidden_literals,
)
from cfd_rsi.genome import GenomeStore, GenomeVersion, canonical_digest, diff_genomes
from cfd_rsi.sim_memory import SIMRecord, SIMStore, extract_failure_signature

PROTOCOL_VERSION = "ch4-autonomous-ast-rsi-v2"
BRIDGE_JS = Path(__file__).resolve().parent / "pi_cfd_bridge.mjs"
DEFAULT_RUN_DIR = Path(__file__).resolve().parent / "runs" / "autonomous_ast_rsi_v2"

# Pre-registered call budget constants (25 + 66 + 66 + 42 = 199 < 200 hard cap)
BASELINE_BUDGET = 25
DEV_BUDGET_PER_ARM = 66
TEST_RESERVE_BUDGET = 42
GLOBAL_HARD_CAP = BASELINE_BUDGET + 2 * DEV_BUDGET_PER_ARM + TEST_RESERVE_BUDGET  # 199
MAX_RSI_ROUNDS = 6
MAX_ONESHOT_TRIALS = 4
MAX_PROMPT_UTF8_BYTES = 18500

PROPOSAL_TOP_KEYS = frozenset({"upsert_functions", "upsert_playbook", "preflight_code", "target_families"})

RETRYABLE_TRANSPORT_ERRORS = frozenset(
    {"UND_ERR_CONNECT_TIMEOUT", "ECONNRESET", "ETIMEDOUT", "UND_ERR_SOCKET", "fetch failed", "AbortError", "TimeoutError"}
)

FROZEN_STUDY_FILES: tuple[str, ...] = (
    "AUTONOMOUS_RSI_PROTOCOL.md",
    "cfd_rsi/ast_sandbox.py",
    "cfd_rsi/autonomous_benchmark.py",
    "cfd_rsi/autonomous_rsi_study.py",
    "cfd_rsi/genome.py",
    "cfd_rsi/archive_gate.py",
    "cfd_rsi/sim_memory.py",
    "cfd_rsi/pi_cfd_bridge.mjs",
    "water-pi.mjs",
)


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract_proposal_json(raw_text: str, stop_reason: str | None) -> tuple[dict[str, Any] | None, list[str]]:
    """Parse outer proposal JSON strictly; flag `stop == 'length'` truncation instead of matching inner braces."""
    if stop_reason == "length":
        return None, ["proposal_truncated_at_1200_max_tokens"]
    parsed = extract_json_object(raw_text)
    if not isinstance(parsed, dict) or not (set(parsed.keys()) & PROPOSAL_TOP_KEYS):
        return None, ["missing_top_level_proposal_keys"]
    return parsed, []


class BudgetSliceExhausted(RuntimeError):
    """Raised when an individual arm's pre-registered development call budget is reached."""


class TransportIsolatedBridge:
    """Pi SDK bridge isolating transient network retries from logical call budgets."""

    def __init__(
        self,
        run_dir: Path,
        *,
        max_logical_requests: int = GLOBAL_HARD_CAP,
        max_transport_retries: int = 2,
        backoff_seconds: tuple[float, ...] = (2.0, 5.0),
        max_consecutive_logical_errors: int = 3,
        ask_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.run_dir = run_dir
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.run_dir / "ledger.jsonl"
        self.max_logical_requests = max_logical_requests
        self.max_transport_retries = max_transport_retries
        self.backoff_seconds = backoff_seconds
        self.max_consecutive_logical_errors = max_consecutive_logical_errors
        self.logical_calls = 0
        self.physical_attempts = 0
        self.transport_retries_total = 0
        self.transport_failures_unrecovered = 0
        self.consecutive_logical_errors = 0
        self._ask_fn = ask_fn
        self._proc: subprocess.Popen[str] | None = None
        if self._ask_fn is None:
            self._proc = subprocess.Popen(
                ["node", str(BRIDGE_JS)],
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
        raw = self._proc.stdout.readline()
        if not raw:
            err = self._proc.stderr.read() if self._proc.stderr else ""
            raise RuntimeError(f"pi_cfd_bridge exited unexpectedly: {err[:300]}")
        return json.loads(raw)

    def ask(self, *, tag: str, system: str, user: str, arm_cap_at: int | None = None) -> dict[str, Any]:
        if self.logical_calls >= self.max_logical_requests:
            raise RuntimeError(f"Global logical budget cap {self.max_logical_requests} reached")
        if arm_cap_at is not None and self.logical_calls >= arm_cap_at:
            raise BudgetSliceExhausted(f"Arm logical sub-budget cap ({arm_cap_at}) reached before {tag}")

        total_bytes = len((system + user).encode("utf-8"))
        if total_bytes > MAX_PROMPT_UTF8_BYTES:
            user = user[: max(1000, len(user) - (total_bytes - MAX_PROMPT_UTF8_BYTES) - 200)]

        self.logical_calls += 1
        logical_seq = self.logical_calls
        last_resp: dict[str, Any] = {}

        for attempt in range(1, self.max_transport_retries + 2):
            self.physical_attempts += 1
            req_id = f"req-{logical_seq:03d}-a{attempt}-{tag}"
            is_retry = attempt > 1
            if is_retry:
                self.transport_retries_total += 1
            self._append_ledger(
                {
                    "ts": time.time(),
                    "logical_seq": logical_seq,
                    "attempt": attempt,
                    "is_transport_retry": is_retry,
                    "id": req_id,
                    "tag": tag,
                    "status": "reserved",
                    "system_sha256": hashlib.sha256(system.encode("utf-8")).hexdigest()[:16],
                }
            )
            resp = self._invoke_once({"id": req_id, "system": system, "user": user, "inputLimit": 24000})
            last_resp = resp
            t_err = resp.get("transportError") or resp.get("hostError")
            ok_http = resp.get("httpStatus") == 200 and resp.get("stop") not in {"error", "aborted"}
            retryable = (not ok_http) and (str(t_err) in RETRYABLE_TRANSPORT_ERRORS) and (resp.get("httpStatus") is None)

            self._append_ledger(
                {
                    "ts": time.time(),
                    "logical_seq": logical_seq,
                    "attempt": attempt,
                    "is_transport_retry": is_retry,
                    "id": req_id,
                    "tag": tag,
                    "status": "settled" if ok_http else ("transport_retryable_fail" if retryable else "failed"),
                    "httpStatus": resp.get("httpStatus"),
                    "stop": resp.get("stop"),
                    "transportError": t_err,
                    "ms": resp.get("ms"),
                    "usage": resp.get("usage"),
                    "system_sha256": hashlib.sha256(system.encode("utf-8")).hexdigest()[:16],
                }
            )
            if ok_http:
                self.consecutive_logical_errors = 0
                return resp
            if retryable and attempt <= self.max_transport_retries:
                delay = self.backoff_seconds[min(attempt - 1, len(self.backoff_seconds) - 1)]
                if delay > 0:
                    time.sleep(delay)
                continue

            if retryable:
                self.transport_failures_unrecovered += 1
            self.consecutive_logical_errors += 1
            if self.consecutive_logical_errors >= self.max_consecutive_logical_errors:
                raise RuntimeError(f"Aborted after {self.consecutive_logical_errors} consecutive logical/transport failures")
            return resp
        return last_resp

    def _append_ledger(self, record: dict[str, Any]) -> None:
        with self.ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def close(self) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.stdin:
                self._proc.stdin.close()
            self._proc.wait(timeout=5)
        except Exception:
            self._proc.kill()


def summarize_ledger(ledger_path: Path) -> dict[str, Any]:
    if not ledger_path.is_file():
        return {"logical_calls": 0, "physical_attempts": 0, "settled_calls": 0}
    rows = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    outcomes = [r for r in rows if r.get("status") != "reserved"]
    settled = [r for r in outcomes if r.get("status") == "settled"]
    transport_fails = [r for r in outcomes if r.get("status") == "transport_retryable_fail"]
    hard_fails = [r for r in outcomes if r.get("status") == "failed"]
    logical_ids = {r.get("logical_seq") for r in outcomes}
    settled_logical = {r.get("logical_seq") for r in settled}
    return {
        "logical_calls": len(logical_ids),
        "physical_attempts": len(outcomes),
        "settled_calls": len(settled),
        "recovered_after_retry": len(settled_logical) - sum(1 for r in settled if r.get("attempt") == 1),
        "transport_retryable_events": len(transport_fails),
        "unrecovered_logical_failures": len(logical_ids - settled_logical),
        "hard_non_transport_failures": len(hard_fails),
        "tokens_input": sum((r.get("usage") or {}).get("input", 0) for r in settled),
        "tokens_output": sum((r.get("usage") or {}).get("output", 0) for r in settled),
        "tokens_cache_read": sum((r.get("usage") or {}).get("cacheRead", 0) for r in settled),
        "settled_ms_sum": sum((r.get("ms") or 0) for r in settled),
    }


# ============================================================================
# Family-Scoped Skill & Playbook Isolation (Eliminating Context Distraction)
# ============================================================================


def get_family_scoped_functions(genome: GenomeVersion, family: str) -> dict[str, dict[str, str]]:
    all_fns: dict[str, dict[str, str]] = genome.skills.get("functions", {})
    return {
        name: spec
        for name, spec in all_fns.items()
        if isinstance(spec, dict) and spec.get("family", "general") in {family, "general", ""}
    }


def get_family_scoped_playbook(genome: GenomeVersion, family: str) -> list[str]:
    pb: dict[str, list[str]] = genome.skills.get("playbook", {})
    rules: list[str] = []
    for key in ("general", family):
        if isinstance(pb.get(key), list):
            rules.extend(str(r) for r in pb[key] if str(r).strip())
    return rules


def render_task_system_prompt(genome: GenomeVersion, family: str) -> str:
    scoped_fns = get_family_scoped_functions(genome, family)
    scoped_rules = get_family_scoped_playbook(genome, family)
    preamble = str(genome.meta_strategy.get("task_preamble", "")).strip()

    parts = [
        "You are an OpenFOAM/blastFoam simulation verification assistant.",
        "Always emit a single valid JSON object ONLY (no prose outside JSON).",
    ]
    if (scoped_fns or scoped_rules) and preamble:
        parts.append(f"Execution Guidance: {preamble}")

    if scoped_fns:
        fn_lines = []
        for name, spec in sorted(scoped_fns.items()):
            fam_tag = spec.get("family") or "general"
            sig = spec.get("signature", f"{name}(...)")
            desc = spec.get("description", "")
            fn_lines.append(f"- {name} [family={fam_tag}]: `{sig}` — {desc}")
        parts.append(
            "Synthesized Sandbox Python Functions Available:\n"
            + "\n".join(fn_lines)
            + "\nEmit ONLY `{\"tool_call\": {\"name\": \"<fn_name>\", \"arguments\": {}}}` in Turn 1 to execute `<fn_name>`! "
            "All keys from `Public Inputs JSON` are automatically bound as keyword arguments to `<fn_name>`. "
            "Wait for the deterministic sandbox output before emitting the final JSON."
        )
    else:
        parts.append("Compute all required values carefully according to the specification and emit the requested JSON keys.")

    if scoped_rules:
        parts.append("Domain Playbook Rules:\n" + "\n".join(f"- [{family}] {r}" for r in scoped_rules))

    return "\n\n".join(parts)


def slice_execution_digest(genome: GenomeVersion, family: str) -> str:
    """Canonical digest of all execution components active on `family` (prompt + scoped code + preflight)."""
    scoped_fns = get_family_scoped_functions(genome, family)
    payload = {
        "system_prompt": render_task_system_prompt(genome, family),
        "scoped_code": {k: v.get("code", "") for k, v in sorted(scoped_fns.items())},
        "preflight_code": str(genome.preflight_policy.get("code", "")),
    }
    return canonical_digest(payload)


def run_single_autonomous_task(
    client: TransportIsolatedBridge,
    task: AutonomousCFDTask,
    genome: GenomeVersion,
    tag_prefix: str,
    *,
    arm_cap_at: int | None = None,
) -> dict[str, Any]:
    sys_prompt = render_task_system_prompt(genome, task.family)
    sys_hash = hashlib.sha256(sys_prompt.encode("utf-8")).hexdigest()[:16]
    scoped_fns = get_family_scoped_functions(genome, task.family)
    all_helper_sources = {
        k: v.get("code", "") for k, v in genome.skills.get("functions", {}).items() if isinstance(v, dict)
    }
    preflight_code = str(genome.preflight_policy.get("code", ""))

    tool_trace: list[dict[str, Any]] = []
    preflight_triggered = False

    resp1 = client.ask(tag=f"{tag_prefix}-{task.task_id}-t1", system=sys_prompt, user=task.task_prompt, arm_cap_at=arm_cap_at)
    out_text = resp1.get("output", "")
    parsed1 = extract_json_object(out_text)

    if scoped_fns and isinstance(parsed1, dict) and isinstance(parsed1.get("tool_call"), dict):
        tc = parsed1["tool_call"]
        fn_name = str(tc.get("name", ""))
        fn_args = tc.get("arguments") if isinstance(tc.get("arguments"), dict) else {}
        if fn_name in scoped_fns:
            sb_res = execute_sandbox_function(
                scoped_fns[fn_name].get("code", ""),
                fn_name,
                fn_args,
                public_inputs=task.public_inputs,
                helper_sources=all_helper_sources,
            )
        else:
            sb_res = {"ok": False, "error_type": "UnknownFunction", "error": f"Function {fn_name!r} not mounted for {task.family}."}
        tool_trace.append({"turn": 1, "tool": fn_name, "arguments": fn_args, "sandbox_result": sb_res})
        followup = (
            f"{task.task_prompt}\n\n"
            f"Sandbox execution of `{fn_name}` returned:\n{json.dumps(sb_res, ensure_ascii=False)}\n\n"
            "Now emit ONLY the final requested JSON object with exact keys and strict JSON types (no `tool_call`)."
        )
        resp2 = client.ask(tag=f"{tag_prefix}-{task.task_id}-t2", system=sys_prompt, user=followup, arm_cap_at=arm_cap_at)
        out_text = resp2.get("output", "")

    if preflight_code.strip():
        draft = extract_json_object(out_text)
        pre_res = execute_preflight_code(
            preflight_code,
            family=task.family,
            draft=draft,
            public_inputs=task.public_inputs,
            helper_sources=all_helper_sources,
        )
        issues = pre_res.get("issues", [])
        if issues:
            preflight_triggered = True
            tool_trace.append({"turn": "preflight", "issues": issues})
            repair_prompt = (
                f"{task.task_prompt}\n\n"
                f"Your draft JSON:\n{json.dumps(draft, ensure_ascii=False)}\n"
                f"Failed deterministic `check_draft` preflight assertions:\n- " + "\n- ".join(issues) + "\n\n"
                "Fix all listed preflight issues and emit ONLY the corrected final JSON object."
            )
            resp3 = client.ask(tag=f"{tag_prefix}-{task.task_id}-t3", system=sys_prompt, user=repair_prompt, arm_cap_at=arm_cap_at)
            out_text = resp3.get("output", "")

    verdict = evaluate_autonomous_task(task, out_text)
    return {
        "task_id": task.task_id,
        "family": task.family,
        "split": task.split,
        "genome_id": genome.version_id,
        "system_sha256": sys_hash,
        "passed": verdict["passed"],
        "fields": verdict["fields"],
        "reasons": verdict["reasons"],
        "parsed": verdict["parsed"],
        "raw_output": out_text[:800],
        "tool_trace": tool_trace,
        "preflight_triggered": preflight_triggered,
        "error_signature": extract_failure_signature(" ".join(verdict["reasons"]) + " " + task.error_log)["signature"],
    }


def eval_task_list(
    client: TransportIsolatedBridge,
    tasks: list[AutonomousCFDTask],
    genome: GenomeVersion,
    tag_prefix: str,
    *,
    arm_cap_at: int | None = None,
) -> dict[str, Any]:
    outcomes = [
        run_single_autonomous_task(client, t, genome, tag_prefix, arm_cap_at=arm_cap_at)
        for t in tasks
    ]
    return summarize_outcomes(outcomes)


def summarize_outcomes(outcomes: list[dict[str, Any]]) -> dict[str, Any]:
    by_family: dict[str, list[bool]] = {}
    for o in outcomes:
        by_family.setdefault(o["family"], []).append(bool(o["passed"]))
    score = sum(1 for o in outcomes if o["passed"]) / max(1, len(outcomes))
    behaviors = {fam: sum(vals) / len(vals) for fam, vals in by_family.items()}
    task_pass_map = {o["task_id"]: bool(o["passed"]) for o in outcomes}
    tool_calls = sum(len([x for x in o.get("tool_trace", []) if x.get("turn") == 1]) for o in outcomes)
    return {
        "score": round(score, 4),
        "passed_count": sum(1 for o in outcomes if o["passed"]),
        "total_count": len(outcomes),
        "behaviors": behaviors,
        "task_pass_map": task_pass_map,
        "tool_calls_used": tool_calls,
        "outcomes": outcomes,
    }


# ============================================================================
# Offline Smoke Preflight + Component-Aware Two-Stage Attributable Gate
# ============================================================================


def smoke_check_candidate_on_dev_inputs(
    candidate: GenomeVersion,
    dev_tasks: list[AutonomousCFDTask],
    changed_fn_names: list[str],
) -> list[str]:
    """Zero-LLM-call runtime smoke test executing candidate Python functions on `dev` public_inputs."""
    functions: dict[str, dict[str, str]] = candidate.skills.get("functions", {})
    helper_sources = {k: v.get("code", "") for k, v in functions.items() if isinstance(v, dict)}
    by_fam = {t.family: t for t in dev_tasks}
    issues: list[str] = []

    for fn_name in changed_fn_names:
        spec = functions.get(fn_name, {})
        target_fam = spec.get("family", "")
        sample_tasks = [by_fam[target_fam]] if target_fam in by_fam else dev_tasks[:1]
        for t in sample_tasks:
            res = execute_sandbox_function(
                spec.get("code", ""),
                fn_name,
                {},
                public_inputs=t.public_inputs,
                helper_sources=helper_sources,
            )
            if not res["ok"]:
                issues.append(f"Function `{fn_name}` failed on `{t.family}` dev public_inputs: {res['error_type']}: {res['error']}")
            elif not isinstance(res["result"], dict):
                issues.append(f"Function `{fn_name}` returned `{type(res['result']).__name__}`; must return a JSON dict of output keys.")

    pre_code = str(candidate.preflight_policy.get("code", ""))
    if pre_code.strip():
        for t in dev_tasks[:2]:
            p_res = execute_preflight_code(
                pre_code,
                family=t.family,
                draft={},
                public_inputs=t.public_inputs,
                helper_sources=helper_sources,
            )
            if not p_res["ok"]:
                issues.append(f"`check_draft` crashed on `{t.family}` empty draft: {p_res.get('sandbox_error')}")

    return issues


@dataclass(frozen=True)
class TwoStageGateResult:
    accepted: bool
    reason: str
    stage_stopped: str
    target_families: tuple[str, ...]
    attributed_families: tuple[str, ...]
    regressed_tasks: tuple[str, ...]
    stage2_retested_tasks: tuple[str, ...]
    val_summary: dict[str, Any] | None


def evaluate_two_stage_attributable_gate(
    client: TransportIsolatedBridge,
    *,
    parent: GenomeVersion,
    parent_val_summary: dict[str, Any],
    candidate: GenomeVersion,
    val_tasks: list[AutonomousCFDTask],
    target_families: tuple[str, ...],
    tag_prefix: str,
    arm_cap_at: int,
) -> TwoStageGateResult:
    """RSEA held-out task-level non-regression + HarnessLens target-slice & component-impact verification."""
    diff = diff_genomes(parent, candidate)
    if not diff["changed_components"]:
        return TwoStageGateResult(False, "no_op_edit", "pre_gate", target_families, (), (), (), None)

    valid_targets = tuple(f for f in target_families if f in FAMILIES) or FAMILIES
    target_val_tasks = [t for t in val_tasks if t.family in valid_targets]
    nontarget_val_tasks = [t for t in val_tasks if t.family not in valid_targets]

    parent_pass_map: dict[str, bool] = parent_val_summary["task_pass_map"]
    parent_beh: dict[str, float] = parent_val_summary["behaviors"]

    # Stage 1: Evaluate ONLY targeted behavior slices first
    s1_outcomes = [
        run_single_autonomous_task(client, t, candidate, f"{tag_prefix}-s1", arm_cap_at=arm_cap_at)
        for t in target_val_tasks
    ]
    s1_summary = summarize_outcomes(s1_outcomes)

    s1_regressed = tuple(
        t.task_id
        for t in target_val_tasks
        if parent_pass_map.get(t.task_id, False) and not s1_summary["task_pass_map"].get(t.task_id, False)
    )
    if s1_regressed:
        return TwoStageGateResult(
            False,
            "target_slice_task_regression",
            "stage1_target_slice",
            valid_targets,
            (),
            s1_regressed,
            (),
            s1_summary,
        )

    attributed = tuple(
        fam for fam in valid_targets if s1_summary["behaviors"].get(fam, 0.0) > parent_beh.get(fam, 0.0) + 1e-9
    )
    if not attributed:
        return TwoStageGateResult(
            False,
            "unattributed_or_no_target_slice_gain",
            "stage1_target_slice",
            valid_targets,
            (),
            (),
            (),
            s1_summary,
        )

    # Stage 2: Re-verify previously solved non-target tasks whose family execution state actually changed
    affected_retained_nontarget = [
        t
        for t in nontarget_val_tasks
        if parent_pass_map.get(t.task_id, False)
        and slice_execution_digest(candidate, t.family) != slice_execution_digest(parent, t.family)
    ]
    s2_outcomes = [
        run_single_autonomous_task(client, t, candidate, f"{tag_prefix}-s2", arm_cap_at=arm_cap_at)
        for t in affected_retained_nontarget
    ]
    retested_ids = tuple(t.task_id for t in affected_retained_nontarget)

    fresh_by_id = {o["task_id"]: o for o in (*s1_outcomes, *s2_outcomes)}
    parent_by_id = {o["task_id"]: o for o in parent_val_summary["outcomes"]}
    full_outcomes = [fresh_by_id.get(t.task_id, parent_by_id[t.task_id]) for t in val_tasks]
    full_summary = summarize_outcomes(full_outcomes)

    all_regressed = tuple(
        t.task_id
        for t in val_tasks
        if parent_pass_map.get(t.task_id, False) and not full_summary["task_pass_map"].get(t.task_id, False)
    )
    if all_regressed:
        return TwoStageGateResult(
            False,
            "nontarget_slice_task_regression",
            "stage2_full_val",
            valid_targets,
            attributed,
            all_regressed,
            retested_ids,
            full_summary,
        )

    if full_summary["passed_count"] <= parent_val_summary["passed_count"]:
        return TwoStageGateResult(
            False,
            "no_aggregate_val_gain",
            "stage2_full_val",
            valid_targets,
            attributed,
            (),
            retested_ids,
            full_summary,
        )

    return TwoStageGateResult(
        True,
        "accepted_attributable_nonregressing_gain",
        "stage2_full_val",
        valid_targets,
        attributed,
        (),
        retested_ids,
        full_summary,
    )


# ============================================================================
# Proposal Synthesis & Genome Delta Application (Same Base Model, Temp = 0)
# ============================================================================


def _infer_function_family(fn_name: str, spec_family: str, target_families: list[str]) -> str:
    if spec_family in FAMILIES:
        return spec_family
    low = fn_name.lower()
    for token, fam in (
        ("dict", "dict_repair"),
        ("jwl", "jwl_charge"),
        ("charge", "jwl_charge"),
        ("probe", "probe_impulse"),
        ("impulse", "probe_impulse"),
        ("mesh", "mesh_cfl_2d"),
        ("cfl", "mesh_cfl_2d"),
        ("rout", "routing_preflight"),
    ):
        if token in low:
            return fam
    valid_targets = [f for f in target_families if f in FAMILIES]
    if len(valid_targets) == 1:
        return valid_targets[0]
    return "general"


def apply_proposal_delta(
    parent: GenomeVersion,
    proposal: dict[str, Any],
    *,
    sim_ref: str,
    audit_sha256: str,
) -> tuple[GenomeVersion, list[str]]:
    """Apply incremental (`upsert_functions`, `upsert_playbook`, `preflight_code`) patch onto `parent`."""
    cur_fns = {k: dict(v) for k, v in parent.skills.get("functions", {}).items()}
    cur_pb = {k: list(v) for k, v in parent.skills.get("playbook", {}).items()}
    changed_fns: list[str] = []
    raw_targets = [str(x) for x in (proposal.get("target_families") or []) if isinstance(x, str)]

    raw_upsert_fns = proposal.get("upsert_functions")
    if isinstance(raw_upsert_fns, dict):
        for fn_name, spec in raw_upsert_fns.items():
            if not isinstance(fn_name, str) or not isinstance(spec, dict):
                continue
            code = str(spec.get("code", "")).strip()
            if not code:
                continue
            inferred_fam = _infer_function_family(fn_name, str(spec.get("family", "")).strip(), raw_targets)
            cur_fns[fn_name] = {
                "family": inferred_fam,
                "signature": str(spec.get("signature", f"{fn_name}(**inputs)")).strip()[:160],
                "description": str(spec.get("description", f"Synthesized skill for {inferred_fam}")).strip()[:200],
                "code": code,
            }
            changed_fns.append(fn_name)

    raw_pb = proposal.get("upsert_playbook")
    if isinstance(raw_pb, dict):
        for fam, rules in raw_pb.items():
            if fam in FAMILIES and isinstance(rules, list):
                cleaned_rules = [str(r).strip()[:240] for r in rules if str(r).strip()][:2]
                if cleaned_rules:
                    cur_pb[fam] = cleaned_rules

    new_pre = dict(parent.preflight_policy)
    if isinstance(proposal.get("preflight_code"), str) and proposal["preflight_code"].strip():
        new_pre["code"] = proposal["preflight_code"].strip()

    new_meta = dict(parent.meta_strategy)
    if isinstance(proposal.get("task_preamble"), str) and proposal["task_preamble"].strip():
        new_meta["task_preamble"] = proposal["task_preamble"].strip()[:320]

    cand = GenomeVersion(
        skills={"functions": cur_fns, "playbook": cur_pb},
        preflight_policy=new_pre,
        sim_index_ref=sim_ref,
        meta_strategy=new_meta,
        audit_sha256=audit_sha256,
        parent_ids=(parent.version_id,),
        rationale=str(proposal.get("rationale", "autonomous_patch"))[:300],
    )
    return cand, changed_fns


def save_candidate_record(candidates_dir: Path, cand: GenomeVersion, meta: dict[str, Any]) -> None:
    candidates_dir.mkdir(parents=True, exist_ok=True)
    out = candidates_dir / f"{cand.version_id}.json"
    out.write_text(
        json.dumps({"genome": cand.to_dict(), "evaluation": meta}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def propose_candidate_genome(
    client: TransportIsolatedBridge,
    *,
    tag: str,
    parent: GenomeVersion,
    dev_outcomes: list[dict[str, Any]],
    dev_tasks_by_id: dict[str, AutonomousCFDTask],
    sim_hints: dict[str, list[SIMRecord]] | None,
    guard: AuditSandboxGuard,
    audit_sha256: str,
    sim_ref: str,
    oneshot_mode: bool,
    arm_cap_at: int,
) -> tuple[GenomeVersion, dict[str, Any], list[str], bool]:
    """Generate a candidate genome from `dev_outcomes`, allowing <=1 AST/truncation/smoke repair."""
    failed = [o for o in dev_outcomes if not o["passed"]]
    # Arm-2 focuses strictly on 1 failing family per round (~450 tokens, immune to 1200-token truncation);
    # Arm-1 attempts one-shot synthesis from blank E_0 across failing families.
    target_candidates = failed[:1] if (not oneshot_mode and len(failed) >= 1) else failed
    diag_blocks: list[str] = []
    for o in target_candidates:
        t = dev_tasks_by_id[o["task_id"]]
        diag_blocks.append(
            f"=== Failed Dev Task: family={o['family']} ===\n"
            f"Task Specification & Inputs:\n{t.task_prompt}\n"
            f"Agent Parsed Output: {json.dumps(o['parsed'], ensure_ascii=False)}\n"
            f"Failed Fields: {o['reasons']}\n"
            f"Tool Trace: {json.dumps(o['tool_trace'], ensure_ascii=False)[:360]}"
        )
    if not diag_blocks:
        diag_blocks.append("All dev tasks passed; keep existing verified functions intact.")

    existing_fns = {
        k: {"family": v.get("family"), "signature": v.get("signature")}
        for k, v in parent.skills.get("functions", {}).items()
    }

    sim_text = ""
    if sim_hints is not None:
        pos = [f"[{r.family}] {r.rationale} (delta=+{r.observed_delta:.2f})" for r in sim_hints.get("positives", [])]
        neg = [f"[{r.family}] {r.rationale} -> REJECTED ({r.rejection_reason})" for r in sim_hints.get("negatives", [])]
        sim_text = (
            f"\nSelf-Improvement Memory (SIM):\n"
            f"- Verified positive edits: {pos}\n"
            f"- Rejected edits (DO NOT repeat): {neg}\n"
        )

    scope_note = (
        "ONE-SHOT MODE (max_tokens=1200 strict ceiling!): Starting from blank E_0, write ULTRA-CONCISE Python functions (<=15 lines each, short local variable names, NO comments, omit optional fields) so the entire JSON fits under 950 tokens without truncation!"
        if oneshot_mode
        else "INCREMENTAL SINGLE-FAMILY RSI MODE: Synthesize ONE compact, exact pure-Python function for ONLY the single shown failing family (`<=25` lines, NO comments, `preflight_code` optional `\"\"`). Existing functions in parent are automatically preserved!"
    )

    sys_msg = (
        "You are a self-improving OpenFOAM/blastFoam agent evolving your own pure-Python AST sandbox skills (`T_code`).\n"
        "SANDBOX RULES:\n"
        "1. Allowed imports: ONLY `import math` or `from math import ...`. NO `os`, `sys`, `re`, `io`, `open`, `eval`, or `__` dunder names.\n"
        "2. Write COMPACT pure Python `def` functions (NO docstrings, NO `#` comments) returning a JSON dict with the EXACT requested output keys.\n"
        "3. Parameter binding: All keys in `Public Inputs JSON` are automatically passed as keyword arguments when parameter names match those input keys (or `def fn(inputs):`).\n"
        "4. Always set `\"family\"` inside each function spec to the exact task family name so skills are cleanly isolated by family.\n"
        "5. NEVER hardcode task IDs or dev-specific patch names (sort `mesh_patches` dynamically!).\n"
        "6. Output valid JSON ONLY (must stay well under 1000 tokens)."
    )

    user_msg = (
        f"{scope_note}\n"
        f"Existing synthesized functions in parent genome: {json.dumps(existing_fns, ensure_ascii=False)}\n"
        f"{sim_text}\n"
        + "\n\n".join(diag_blocks)
        + "\n\nReturn JSON ONLY with keys:\n"
        '  "target_families": list[str],\n'
        '  "upsert_functions": { "<fn_name>": {"family": "<exact_family>", "signature": "<fn_name>(...)", "description": "<short>", "code": "import math\\ndef <fn_name>(...):\\n  ..."} },\n'
        '  "upsert_playbook": { "<family>": ["<short rule <=160 chars>"] },\n'
        '  "preflight_code": "",\n'
        '  "task_preamble": "Always call the available sandbox function first.",\n'
        '  "predicted_delta": 0.2,\n'
        '  "rationale": "<1-sentence root-cause & fix>"'
    )

    def _attempt_parse_and_check(resp_obj: dict[str, Any]) -> tuple[GenomeVersion, dict[str, Any], list[str]]:
        prop_parsed, parse_errs = extract_proposal_json(resp_obj.get("output", ""), resp_obj.get("stop"))
        if prop_parsed is None:
            return parent, {}, parse_errs
        cand_tmp, changed = apply_proposal_delta(parent, prop_parsed, sim_ref=sim_ref, audit_sha256=audit_sha256)
        ok_g, g_viols = guard.inspect_genome_candidate(
            candidate_skills=cand_tmp.skills,
            candidate_preflight=cand_tmp.preflight_policy,
            candidate_meta=cand_tmp.meta_strategy,
            expected_audit_sha256=audit_sha256,
            candidate_audit_sha256=cand_tmp.audit_sha256,
        )
        smk = (
            smoke_check_candidate_on_dev_inputs(cand_tmp, list(dev_tasks_by_id.values()), changed)
            if ok_g and (changed or prop_parsed.get("preflight_code"))
            else []
        )
        return cand_tmp, prop_parsed, [*parse_errs, *g_viols, *smk]

    resp = client.ask(tag=tag, system=sys_msg, user=user_msg, arm_cap_at=arm_cap_at)
    cand, prop, all_issues = _attempt_parse_and_check(resp)
    repaired = False

    if all_issues and client.logical_calls < arm_cap_at:
        repaired = True
        trunc_advice = (
            "CRITICAL: Your previous response hit the 1200-token limit and was cut off! Write MUCH shorter code (<=14 lines per function, zero comments, minimal rationale) or cover the top 2–3 families cleanly so the JSON closes!"
            if "proposal_truncated_at_1200_max_tokens" in all_issues
            else "Fix the listed AST/smoke issues and return valid JSON ONLY."
        )
        repair_msg = (
            f"{user_msg}\n\nPrevious proposal failed preflight checks: {json.dumps(all_issues, ensure_ascii=False)}\n"
            f"{trunc_advice}"
        )
        resp_rep = client.ask(tag=f"{tag}-repair", system=sys_msg, user=repair_msg, arm_cap_at=arm_cap_at)
        cand, prop, all_issues = _attempt_parse_and_check(resp_rep)

    return cand, prop, all_issues, repaired


# ============================================================================
# Freeze, Dry-Run, and Full 3-Arm Equal-Budget Execution
# ============================================================================


def build_frozen_plan(run_dir: Path) -> dict[str, Any]:
    tasks = build_autonomous_benchmark_25()
    audit_sha = compute_autonomous_vaudit_sha256()
    file_hashes = {rel: _file_sha256(ROOT / rel) for rel in FROZEN_STUDY_FILES if (ROOT / rel).is_file()}
    return {
        "protocol_version": PROTOCOL_VERSION,
        "audit_sha256": audit_sha,
        "run_dir": str(run_dir),
        "budgets": {
            "baseline_e0": BASELINE_BUDGET,
            "arm1_oneshot_dev_cap": DEV_BUDGET_PER_ARM,
            "arm2_rsi_dev_cap": DEV_BUDGET_PER_ARM,
            "sealed_test_reserve": TEST_RESERVE_BUDGET,
            "global_hard_cap": GLOBAL_HARD_CAP,
        },
        "splits": {
            split: [t.task_id for t in tasks if t.split == split]
            for split in ("dev", "val", "test")
        },
        "forbidden_dev_literals": sorted(get_dev_forbidden_literals()),
        "file_hashes": file_hashes,
    }


def freeze_protocol(run_dir: Path = DEFAULT_RUN_DIR) -> dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=True)
    plan_path = run_dir / "plan.json"
    plan = build_frozen_plan(run_dir)
    if plan_path.is_file():
        existing = json.loads(plan_path.read_text(encoding="utf-8"))
        if existing.get("audit_sha256") != plan["audit_sha256"]:
            raise RuntimeError("Existing plan.json audit_sha256 mismatch; use a fresh run directory.")
        return existing

    src_dir = run_dir / "source"
    for rel in FROZEN_STUDY_FILES:
        src_file = ROOT / rel
        if src_file.is_file():
            dst = src_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst)

    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return plan


def run_autonomous_3arm_study(
    *,
    run_dir: Path = DEFAULT_RUN_DIR,
    ask_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    live_authorized: bool = False,
    backoff_seconds: tuple[float, ...] = (2.0, 5.0),
) -> dict[str, Any]:
    """Execute the pre-registered 3-arm study (`Arm-0`, `Arm-1`, `Arm-2`)."""
    if ask_fn is None and not live_authorized:
        raise PermissionError("Refusing live paid API execution without explicit `--live-authorized` flag.")
    if (run_dir / "ledger.jsonl").is_file():
        raise RuntimeError(f"Refusing overwrite of existing run ledger at {run_dir / 'ledger.jsonl'}")

    plan = freeze_protocol(run_dir)
    audit_sha = plan["audit_sha256"]
    assert audit_sha == compute_autonomous_vaudit_sha256(), "V_audit hash drifted from frozen plan!"

    tasks = list(build_autonomous_benchmark_25())
    dev_tasks = [t for t in tasks if t.split == "dev"]
    val_tasks = [t for t in tasks if t.split == "val"]
    test_tasks = [t for t in tasks if t.split == "test"]
    dev_by_id = {t.task_id: t for t in dev_tasks}

    store = GenomeStore(run_dir / "genomes", expected_audit_sha256=audit_sha)
    candidates_dir = run_dir / "candidates"
    sim = SIMStore(run_dir / "arm2_sim_memory.jsonl")
    archive = ParetoArchive(max_size=6)
    guard = AuditSandboxGuard(forbidden_case_literals=get_dev_forbidden_literals())

    client = TransportIsolatedBridge(
        run_dir,
        max_logical_requests=GLOBAL_HARD_CAP,
        backoff_seconds=backoff_seconds,
        ask_fn=ask_fn,
    )

    try:
        # --------------------------------------------------------------------
        # Phase 1: Shared Frozen Baseline E_0 (Arm-0) — 5 dev + 10 val + 10 test = 25 calls
        # --------------------------------------------------------------------
        e0 = GenomeVersion(
            skills={"functions": {}, "playbook": {}},
            preflight_policy={"code": "", "max_co_limit": 0.5, "min_cells_per_radius": 5.0},
            sim_index_ref="sim-0",
            meta_strategy={"task_preamble": ""},
            audit_sha256=audit_sha,
            rationale="Seed baseline E_0 (zero domain functions, zero preflight code, empty playbook)",
        )
        e0_dev = eval_task_list(client, dev_tasks, e0, "arm0-dev")
        e0_val = eval_task_list(client, val_tasks, e0, "arm0-val")
        e0_test = eval_task_list(client, test_tasks, e0, "arm0-test")
        e0 = store.register(
            GenomeVersion(
                **{
                    **e0.to_dict(),
                    "metrics": {"heldout_score": e0_val["score"], "physical_pass_rate": e0_val["score"], "efficiency": 1.0},
                    "behavior_vector": e0_val["behaviors"],
                }
            )
        )
        archive.try_insert(e0)
        calls_after_e0 = client.logical_calls

        # --------------------------------------------------------------------
        # Phase 2: Arm-1 — Equal-Budget One-Shot Improvement from E_0 (No Inheritance)
        # --------------------------------------------------------------------
        arm1_cap_at = calls_after_e0 + DEV_BUDGET_PER_ARM
        arm1_trials: list[dict[str, Any]] = []
        best_arm1_genome = e0
        best_arm1_val = e0_val

        for k in range(1, MAX_ONESHOT_TRIALS + 1):
            if arm1_cap_at - client.logical_calls < 6:
                break
            shifted_dev = e0_dev["outcomes"][(k - 1) % len(dev_tasks) :] + e0_dev["outcomes"][: (k - 1) % len(dev_tasks)]
            try:
                cand_k, prop_k, pre_issues_k, repaired_k = propose_candidate_genome(
                    client,
                    tag=f"arm1-t{k}-propose",
                    parent=e0,
                    dev_outcomes=shifted_dev,
                    dev_tasks_by_id=dev_by_id,
                    sim_hints=None,
                    guard=guard,
                    audit_sha256=audit_sha,
                    sim_ref="none",
                    oneshot_mode=True,
                    arm_cap_at=arm1_cap_at,
                )
                if pre_issues_k:
                    t_rec = {
                        "trial": k,
                        "parent_id": e0.version_id,
                        "candidate_id": cand_k.version_id,
                        "repaired": repaired_k,
                        "accepted_by_gate": False,
                        "reason": "static_or_smoke_violation",
                        "issues": pre_issues_k,
                    }
                    save_candidate_record(candidates_dir, cand_k, t_rec)
                    arm1_trials.append(t_rec)
                    continue

                fn_fams_k = [
                    v.get("family")
                    for v in cand_k.skills.get("functions", {}).values()
                    if isinstance(v, dict) and v.get("family") in FAMILIES
                ]
                raw_targets_k = [str(f) for f in (prop_k.get("target_families") or []) if f in FAMILIES]
                targets_k = tuple(dict.fromkeys([*raw_targets_k, *fn_fams_k])) or FAMILIES

                gate_k = evaluate_two_stage_attributable_gate(
                    client,
                    parent=e0,
                    parent_val_summary=e0_val,
                    candidate=cand_k,
                    val_tasks=val_tasks,
                    target_families=targets_k,
                    tag_prefix=f"arm1-t{k}-val",
                    arm_cap_at=arm1_cap_at,
                )
                val_score_k = gate_k.val_summary["score"] if gate_k.val_summary else e0_val["score"]
                if gate_k.accepted and gate_k.val_summary is not None:
                    cand_k = store.register(
                        GenomeVersion(
                            **{
                                **cand_k.to_dict(),
                                "metrics": {"heldout_score": val_score_k, "physical_pass_rate": val_score_k, "efficiency": 0.9},
                                "behavior_vector": gate_k.val_summary["behaviors"],
                            }
                        )
                    )
                    if val_score_k > best_arm1_val["score"] + 1e-9:
                        best_arm1_genome = cand_k
                        best_arm1_val = gate_k.val_summary

                t_rec = {
                    "trial": k,
                    "parent_id": e0.version_id,
                    "candidate_id": cand_k.version_id,
                    "repaired": repaired_k,
                    "accepted_by_gate": gate_k.accepted,
                    "reason": gate_k.reason,
                    "stage_stopped": gate_k.stage_stopped,
                    "attributed_families": list(gate_k.attributed_families),
                    "stage2_retested_tasks": list(gate_k.stage2_retested_tasks),
                    "val_score": val_score_k,
                    "synthesized_functions": sorted(cand_k.skills.get("functions", {}).keys()),
                }
                save_candidate_record(candidates_dir, cand_k, t_rec)
                arm1_trials.append(t_rec)
            except BudgetSliceExhausted as exc:
                arm1_trials.append({"trial": k, "accepted_by_gate": False, "reason": "arm_dev_budget_exhausted", "detail": str(exc)})
                break

        arm1_dev_calls_used = client.logical_calls - calls_after_e0

        # --------------------------------------------------------------------
        # Phase 3: Arm-2 — Multi-Round Recursive Self-Improvement (Sequential Inheritance + SIM)
        # --------------------------------------------------------------------
        calls_before_arm2 = client.logical_calls
        arm2_cap_at = calls_before_arm2 + DEV_BUDGET_PER_ARM
        active_rsi = e0
        active_val = e0_val
        current_dev_map: dict[str, dict[str, Any]] = {o["task_id"]: o for o in e0_dev["outcomes"]}
        arm2_rounds: list[dict[str, Any]] = []
        accepted_in_prev_round = False
        last_attributed_fams: tuple[str, ...] = ()
        consecutive_rejects_on_same_fam: dict[str, int] = {}

        for r_idx in range(1, MAX_RSI_ROUNDS + 1):
            if arm2_cap_at - client.logical_calls < 6:
                break
            try:
                inheritance_verified_tasks: list[str] = []
                if accepted_in_prev_round:
                    probe_dev_list = [t for t in dev_tasks if t.family in last_attributed_fams] or dev_tasks[:1]
                    for dt in probe_dev_list:
                        fresh_out = run_single_autonomous_task(
                            client, dt, active_rsi, f"arm2-r{r_idx}-dev", arm_cap_at=arm2_cap_at
                        )
                        current_dev_map[dt.task_id] = fresh_out
                        inheritance_verified_tasks.append(dt.task_id)

                ordered_dev_outcomes = [current_dev_map[t.task_id] for t in dev_tasks]
                unsolved_now = [o for o in ordered_dev_outcomes if not o["passed"]]
                if active_val["passed_count"] >= len(val_tasks) or not unsolved_now:
                    arm2_rounds.append(
                        {
                            "round": r_idx,
                            "deployed_after_round": active_rsi.version_id,
                            "inheritance_verified_dev_tasks": inheritance_verified_tasks,
                            "status": "converged_all_target_dev_or_val_solved",
                        }
                    )
                    break

                # Rotate away from a family temporarily if it failed twice in a row so one hard family never starves others
                unsolved_now.sort(key=lambda o: consecutive_rejects_on_same_fam.get(o["family"], 0))
                primary_sig = unsolved_now[0]["error_signature"]
                primary_fam = unsolved_now[0]["family"]
                sim_hints = sim.retrieve(error_signature=primary_sig, family=primary_fam, top_k=5)

                cand_r, prop_r, pre_issues_r, repaired_r = propose_candidate_genome(
                    client,
                    tag=f"arm2-r{r_idx}-propose",
                    parent=active_rsi,
                    dev_outcomes=unsolved_now,
                    dev_tasks_by_id=dev_by_id,
                    sim_hints=sim_hints,
                    guard=guard,
                    audit_sha256=audit_sha,
                    sim_ref=f"sim-{sim.count()}",
                    oneshot_mode=False,
                    arm_cap_at=arm2_cap_at,
                )

                rationale_r = str(prop_r.get("rationale", f"round_{r_idx}_patch"))[:260]
                pred_delta = float(prop_r.get("predicted_delta", 0.2)) if isinstance(prop_r.get("predicted_delta"), (int, float)) else 0.2

                if sim.should_inhibit(error_signature=primary_sig, rationale=rationale_r):
                    pre_issues_r = [*pre_issues_r, "sim_inhibited_duplicate_failed_rationale"]

                if pre_issues_r:
                    consecutive_rejects_on_same_fam[primary_fam] = consecutive_rejects_on_same_fam.get(primary_fam, 0) + 1
                    sim.append(
                        SIMRecord(
                            error_signature=primary_sig,
                            family=primary_fam,
                            rationale=rationale_r,
                            edit_diff={"issues": pre_issues_r},
                            predicted_delta=pred_delta,
                            observed_delta=0.0,
                            accepted=False,
                            rejection_reason="; ".join(pre_issues_r)[:240],
                        )
                    )
                    accepted_in_prev_round = False
                    last_attributed_fams = ()
                    r_rec = {
                        "round": r_idx,
                        "parent_id": active_rsi.version_id,
                        "candidate_id": cand_r.version_id,
                        "deployed_after_round": active_rsi.version_id,
                        "inheritance_verified_dev_tasks": inheritance_verified_tasks,
                        "repaired": repaired_r,
                        "target_families": [primary_fam],
                        "accepted": False,
                        "reason": "static_smoke_or_sim_guard",
                        "issues": pre_issues_r,
                    }
                    save_candidate_record(candidates_dir, cand_r, r_rec)
                    arm2_rounds.append(r_rec)
                    continue

                targets_r = tuple(str(f) for f in (prop_r.get("target_families") or [primary_fam]) if f in FAMILIES) or (primary_fam,)
                gate_r = evaluate_two_stage_attributable_gate(
                    client,
                    parent=active_rsi,
                    parent_val_summary=active_val,
                    candidate=cand_r,
                    val_tasks=val_tasks,
                    target_families=targets_r,
                    tag_prefix=f"arm2-r{r_idx}-val",
                    arm_cap_at=arm2_cap_at,
                )
                parent_val_before = active_val["score"]
                cand_val_score = gate_r.val_summary["score"] if gate_r.val_summary else parent_val_before
                obs_delta = round(cand_val_score - parent_val_before, 4) if gate_r.stage_stopped == "stage2_full_val" else 0.0

                sim.append(
                    SIMRecord(
                        error_signature=primary_sig,
                        family=targets_r[0],
                        rationale=rationale_r,
                        edit_diff={"functions": sorted(cand_r.skills.get("functions", {}).keys())},
                        predicted_delta=pred_delta,
                        observed_delta=obs_delta,
                        accepted=gate_r.accepted,
                        rejection_reason="" if gate_r.accepted else gate_r.reason,
                        eval_context={"parent_val": parent_val_before, "cand_val": cand_val_score, "stage": gate_r.stage_stopped},
                    )
                )

                if gate_r.accepted and gate_r.val_summary is not None:
                    cand_r = store.register(
                        GenomeVersion(
                            **{
                                **cand_r.to_dict(),
                                "metrics": {
                                    "heldout_score": cand_val_score,
                                    "physical_pass_rate": cand_val_score,
                                    "efficiency": round(max(0.5, 1.0 - 0.05 * len(cand_r.skills.get("functions", {}))), 3),
                                },
                                "behavior_vector": gate_r.val_summary["behaviors"],
                            }
                        )
                    )
                    archive.try_insert(cand_r)
                    active_rsi = cand_r
                    active_val = gate_r.val_summary
                    accepted_in_prev_round = True
                    last_attributed_fams = gate_r.attributed_families
                    for fam_ok in gate_r.attributed_families:
                        consecutive_rejects_on_same_fam[fam_ok] = 0
                else:
                    accepted_in_prev_round = False
                    last_attributed_fams = ()
                    consecutive_rejects_on_same_fam[primary_fam] = consecutive_rejects_on_same_fam.get(primary_fam, 0) + 1

                r_rec = {
                    "round": r_idx,
                    "parent_id": cand_r.parent_ids[0],
                    "candidate_id": cand_r.version_id,
                    "deployed_after_round": active_rsi.version_id,
                    "inheritance_verified_dev_tasks": inheritance_verified_tasks,
                    "repaired": repaired_r,
                    "target_families": list(targets_r),
                    "attributed_families": list(gate_r.attributed_families),
                    "stage2_retested_tasks": list(gate_r.stage2_retested_tasks),
                    "accepted": gate_r.accepted,
                    "reason": gate_r.reason,
                    "stage_stopped": gate_r.stage_stopped,
                    "parent_val_score": parent_val_before,
                    "candidate_val_score": cand_val_score,
                    "synthesized_functions": sorted(cand_r.skills.get("functions", {}).keys()),
                }
                save_candidate_record(candidates_dir, cand_r, r_rec)
                arm2_rounds.append(r_rec)
            except BudgetSliceExhausted as exc:
                arm2_rounds.append({"round": r_idx, "accepted": False, "reason": "arm_dev_budget_exhausted", "detail": str(exc)})
                break

        # Final wire-level inheritance check on dev if the last executed round accepted a new state
        if accepted_in_prev_round and (arm2_cap_at - client.logical_calls >= 2):
            probe_dt = next((t for t in dev_tasks if t.family in last_attributed_fams), dev_tasks[0])
            fresh_final = run_single_autonomous_task(
                client, probe_dt, active_rsi, "arm2-final-dev-inherit", arm_cap_at=arm2_cap_at
            )
            current_dev_map[probe_dt.task_id] = fresh_final
            arm2_rounds.append(
                {
                    "round": "post_loop_inheritance_check",
                    "deployed_after_round": active_rsi.version_id,
                    "inheritance_verified_dev_tasks": [probe_dt.task_id],
                    "dev_task_passed": fresh_final["passed"],
                }
            )

        arm2_dev_calls_used = client.logical_calls - calls_before_arm2

        # --------------------------------------------------------------------
        # Phase 4: Sealed Independent Evaluation on `10 test` Tasks
        # --------------------------------------------------------------------
        arm1_test = (
            e0_test
            if best_arm1_genome.version_id == e0.version_id
            else eval_task_list(client, test_tasks, best_arm1_genome, "arm1-final-test")
        )
        arm2_test = (
            e0_test
            if active_rsi.version_id == e0.version_id
            else eval_task_list(client, test_tasks, active_rsi, "arm2-final-test")
        )

    finally:
        client.close()

    ledger_summary = summarize_ledger(client.ledger_path)
    summary = {
        "protocol_version": PROTOCOL_VERSION,
        "audit_sha256": audit_sha,
        "budgets": {
            "global_hard_cap": GLOBAL_HARD_CAP,
            "dev_budget_per_arm_cap": DEV_BUDGET_PER_ARM,
            "baseline_calls_used": calls_after_e0,
            "arm1_oneshot_dev_calls_used": arm1_dev_calls_used,
            "arm2_rsi_dev_calls_used": arm2_dev_calls_used,
            "total_logical_calls_used": ledger_summary["logical_calls"],
        },
        "ledger_isolation": ledger_summary,
        "arms": {
            "Arm0_frozen_baseline": {
                "deployed_version": e0.version_id,
                "dev_score": e0_dev["score"],
                "val_score": e0_val["score"],
                "test_score": e0_test["score"],
                "test_passed": f"{e0_test['passed_count']}/{e0_test['total_count']}",
                "test_behaviors": e0_test["behaviors"],
                "test_outcomes": e0_test["outcomes"],
            },
            "Arm1_equal_budget_oneshot": {
                "deployed_version": best_arm1_genome.version_id,
                "synthesized_functions": sorted(best_arm1_genome.skills.get("functions", {}).keys()),
                "dev_calls_used": arm1_dev_calls_used,
                "val_score": best_arm1_val["score"],
                "test_score": arm1_test["score"],
                "test_passed": f"{arm1_test['passed_count']}/{arm1_test['total_count']}",
                "test_behaviors": arm1_test["behaviors"],
                "trials": arm1_trials,
                "test_outcomes": arm1_test["outcomes"],
            },
            "Arm2_recursive_ast_rsi": {
                "deployed_version": active_rsi.version_id,
                "lineage": store.lineage(active_rsi.version_id),
                "synthesized_functions": sorted(active_rsi.skills.get("functions", {}).keys()),
                "has_preflight_code": bool(str(active_rsi.preflight_policy.get("code", "")).strip()),
                "sim_records_count": sim.count(),
                "pareto_archive_size": len(archive.frontier),
                "dev_calls_used": arm2_dev_calls_used,
                "val_score": active_val["score"],
                "test_score": arm2_test["score"],
                "test_passed": f"{arm2_test['passed_count']}/{arm2_test['total_count']}",
                "test_behaviors": arm2_test["behaviors"],
                "rounds": arm2_rounds,
                "test_outcomes": arm2_test["outcomes"],
            },
        },
    }
    out_file = run_dir / "study_summary.json"
    out_file.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    seal = {"summary_sha256": canonical_digest(summary), "audit_sha256": audit_sha}
    (run_dir / "study_seal.json").write_text(json.dumps(seal, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Chapter 4 Plan A (v2) Autonomous AST Sandbox RSI Study")
    parser.add_argument("command", choices=("freeze", "dry-run", "run"))
    parser.add_argument("--run-dir", default=str(DEFAULT_RUN_DIR))
    parser.add_argument("--live-authorized", action="store_true", help="Explicit authorization for paid API calls.")
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    if args.command == "freeze":
        plan = freeze_protocol(run_dir)
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return
    if args.command == "dry-run":
        plan = build_frozen_plan(run_dir)
        print(json.dumps({"mode": "dry_run_zero_calls", **plan}, ensure_ascii=False, indent=2))
        return
    if args.command == "run":
        res = run_autonomous_3arm_study(run_dir=run_dir, live_authorized=args.live_authorized)
        print(
            json.dumps(
                {
                    "protocol_version": res["protocol_version"],
                    "audit_sha256": res["audit_sha256"],
                    "budgets": res["budgets"],
                    "Arm0_test": res["arms"]["Arm0_frozen_baseline"]["test_passed"],
                    "Arm1_test": res["arms"]["Arm1_equal_budget_oneshot"]["test_passed"],
                    "Arm2_test": res["arms"]["Arm2_recursive_ast_rsi"]["test_passed"],
                    "Arm2_lineage": res["arms"]["Arm2_recursive_ast_rsi"]["lineage"],
                    "Arm2_functions": res["arms"]["Arm2_recursive_ast_rsi"]["synthesized_functions"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
