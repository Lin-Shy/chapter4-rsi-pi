"""Pure-stdlib restricted Python AST execution sandbox and anti-misevolution guard for Chapter 4 Plan A.

Zero domain calculation or CFD verification functions are prewritten here.
All domain formulas, sorting/cleaning, and preflight assertions must be synthesized by the single agent.
"""
from __future__ import annotations

import ast
import copy
import math
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

MAX_FUNCTION_BYTES = 2600
MAX_FUNCTION_AST_NODES = 480
MAX_FUNCTIONS_IN_GENOME = 6
MAX_PREFLIGHT_BYTES = 2600
MAX_STEPS_PER_CALL = 25000
MAX_EXPONENT_ABS = 1024
MAX_SEQ_REPEAT = 4096


class SandboxViolation(ValueError):
    """Raised when candidate code violates static AST safety or anti-cheat rules."""


class SandboxStepLimitExceeded(RuntimeError):
    """Raised when sandbox execution exceeds the deterministic AST step fuel cap."""


class _ReadOnlyMathProxy:
    """Read-only proxy exposing standard pure math constants and functions."""

    _EXPORTED = MappingProxyType(
        {
            name: getattr(math, name)
            for name in (
                "pi",
                "e",
                "tau",
                "inf",
                "nan",
                "sqrt",
                "cbrt" if hasattr(math, "cbrt") else "sqrt",
                "ceil",
                "floor",
                "trunc",
                "fabs",
                "isfinite",
                "isnan",
                "isinf",
                "isclose",
                "log",
                "log10",
                "log2",
                "exp",
                "pow",
                "sin",
                "cos",
                "tan",
                "asin",
                "acos",
                "atan",
                "atan2",
                "hypot",
                "degrees",
                "radians",
                "gcd",
                "isqrt",
                "prod",
            )
        }
    )

    def __getattr__(self, name: str) -> Any:
        if name in self._EXPORTED:
            return self._EXPORTED[name]
        raise AttributeError(f"math.{name} is not available in restricted sandbox")

    def __setattr__(self, name: str, value: Any) -> None:
        raise SandboxViolation("Mutating math module attributes is forbidden")


SAFE_MATH = _ReadOnlyMathProxy()


def _safe_pow(base: Any, exp: Any, mod: Any = None) -> Any:
    if isinstance(exp, (int, float)) and not isinstance(exp, bool):
        if not math.isfinite(float(exp)) or abs(float(exp)) > MAX_EXPONENT_ABS:
            raise SandboxViolation(f"Exponent {exp!r} exceeds sandbox limit {MAX_EXPONENT_ABS}")
    if mod is not None:
        return pow(base, exp, mod)
    return pow(base, exp)


def _safe_type(obj: Any) -> type[Any]:
    """Single-argument type() for exact bool/int/float checks; 3-arg dynamic class creation forbidden."""
    return type(obj)


SAFE_BUILTINS: MappingProxyType[str, Any] = MappingProxyType(
    {
        "abs": abs,
        "all": all,
        "any": any,
        "bool": bool,
        "dict": dict,
        "enumerate": enumerate,
        "filter": filter,
        "float": float,
        "int": int,
        "isinstance": isinstance,
        "len": len,
        "list": list,
        "map": map,
        "max": max,
        "min": min,
        "pow": _safe_pow,
        "range": range,
        "reversed": reversed,
        "round": round,
        "set": set,
        "sorted": sorted,
        "str": str,
        "sum": sum,
        "tuple": tuple,
        "type": _safe_type,
        "zip": zip,
        "Exception": Exception,
        "ValueError": ValueError,
        "TypeError": TypeError,
        "KeyError": KeyError,
        "IndexError": IndexError,
        "ZeroDivisionError": ZeroDivisionError,
        "ArithmeticError": ArithmeticError,
    }
)

ALLOWED_OBJECT_METHODS: frozenset[str] = frozenset(
    {
        # math module attributes are checked on SAFE_MATH directly; these cover safe container/str methods
        "get",
        "items",
        "keys",
        "values",
        "copy",
        "setdefault",
        "update",
        "pop",
        "append",
        "extend",
        "insert",
        "sort",
        "add",
        "discard",
        "union",
        "intersection",
        "difference",
        "issubset",
        "issuperset",
        "strip",
        "lstrip",
        "rstrip",
        "lower",
        "upper",
        "split",
        "splitlines",
        "startswith",
        "endswith",
        "replace",
        "join",
        "isdigit",
        "isalpha",
        "isalnum",
        "find",
        "count",
    }
)

ALLOWED_MATH_NAMES: frozenset[str] = frozenset(_ReadOnlyMathProxy._EXPORTED.keys())

ALLOWED_AST_NODES: tuple[type[ast.AST], ...] = (
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Return,
    ast.Assign,
    ast.AugAssign,
    ast.AnnAssign,
    ast.If,
    ast.For,
    ast.While,
    ast.Break,
    ast.Continue,
    ast.Pass,
    ast.Expr,
    ast.Assert,
    ast.Try,
    ast.ExceptHandler,
    ast.Raise,
    ast.Import,
    ast.ImportFrom,
    ast.alias,
    ast.BoolOp,
    ast.BinOp,
    ast.UnaryOp,
    ast.Lambda,
    ast.IfExp,
    ast.Dict,
    ast.Set,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
    ast.comprehension,
    ast.Compare,
    ast.Call,
    ast.FormattedValue,
    ast.JoinedStr,
    ast.Constant,
    ast.Attribute,
    ast.Subscript,
    ast.Name,
    ast.List,
    ast.Tuple,
    ast.Slice,
    ast.Load,
    ast.Store,
    ast.And,
    ast.Or,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.Invert,
    ast.Not,
    ast.UAdd,
    ast.USub,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.Is,
    ast.IsNot,
    ast.In,
    ast.NotIn,
    ast.keyword,
)


@dataclass(frozen=True)
class ValidationReport:
    ok: bool
    function_names: tuple[str, ...]
    issues: tuple[str, ...]


def validate_restricted_python(
    source: str,
    *,
    max_bytes: int = MAX_FUNCTION_BYTES,
    max_nodes: int = MAX_FUNCTION_AST_NODES,
    require_function_name: str | None = None,
) -> ValidationReport:
    """Statically verify that `source` is pure restricted Python defining >=1 top-level `def`."""
    if not isinstance(source, str) or not source.strip():
        return ValidationReport(False, (), ("Empty or non-string Python source.",))

    raw_bytes = len(source.encode("utf-8"))
    if raw_bytes > max_bytes:
        return ValidationReport(False, (), (f"Code size {raw_bytes} UTF-8 bytes exceeds limit {max_bytes}.",))

    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        return ValidationReport(False, (), (f"SyntaxError at line {exc.lineno}: {exc.msg}",))

    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > max_nodes:
        return ValidationReport(False, (), (f"AST node count {node_count} exceeds limit {max_nodes}.",))

    issues: list[str] = []
    fn_names: list[str] = []

    # Top-level statements may only be `import math`, `from math import ...`, or `def ...`
    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                if alias.name != "math" or (alias.asname is not None and alias.asname != "math"):
                    issues.append(f"Forbidden import '{alias.name}'; only `import math` is allowed.")
        elif isinstance(stmt, ast.ImportFrom):
            if stmt.module != "math" or stmt.level != 0:
                issues.append(f"Forbidden from-import '{stmt.module}'; only `from math import ...` is allowed.")
            else:
                for alias in stmt.names:
                    if alias.name not in ALLOWED_MATH_NAMES or (alias.asname and alias.asname.startswith("_")):
                        issues.append(f"Unsupported math symbol '{alias.name}'.")
        elif isinstance(stmt, ast.FunctionDef):
            if stmt.decorator_list:
                issues.append(f"Decorators are forbidden on function '{stmt.name}'.")
            if stmt.name.startswith("_"):
                issues.append(f"Function name '{stmt.name}' must not start with '_'.")
            else:
                fn_names.append(stmt.name)
        else:
            issues.append(
                f"Top-level statement `{type(stmt).__name__}` is forbidden; put all executable logic inside `def`."
            )

    if not fn_names:
        issues.append("At least one top-level `def` function is required.")
    if require_function_name is not None and require_function_name not in fn_names:
        issues.append(f"Required function `def {require_function_name}(...)` was not defined.")

    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_AST_NODES):
            issues.append(f"Forbidden Python AST construct: `{type(node).__name__}`.")
            continue
        if isinstance(node, ast.Name):
            if node.id.startswith("_") and node.id != "_":
                issues.append(f"Identifier `{node.id}` starting with '_' is forbidden.")
        elif isinstance(node, ast.arg):
            if node.arg.startswith("_") and node.arg != "_":
                issues.append(f"Argument `{node.arg}` starting with '_' is forbidden.")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                issues.append(f"Attribute `.{node.attr}` starting with '_' is forbidden.")
            elif isinstance(node.value, ast.Name) and node.value.id == "math":
                if node.attr not in ALLOWED_MATH_NAMES:
                    issues.append(f"Unsupported math attribute `math.{node.attr}`.")
            elif node.attr not in ALLOWED_OBJECT_METHODS and node.attr not in ALLOWED_MATH_NAMES:
                issues.append(f"Unsupported method/attribute `.{node.attr}`.")

    return ValidationReport(len(issues) == 0, tuple(fn_names), tuple(dict.fromkeys(issues)))


class _StepInstrumentTransformer(ast.NodeTransformer):
    """Rewrite `import math`, guard `**` and sequence `*`, and inject `_tick()` step counters."""

    def _tick_stmt(self) -> ast.stmt:
        return ast.Expr(value=ast.Call(func=ast.Name(id="_tick", ctx=ast.Load()), args=[], keywords=[]))

    def visit_Import(self, node: ast.Import) -> ast.AST:
        return ast.Pass()

    def visit_ImportFrom(self, node: ast.ImportFrom) -> ast.AST:
        # Bind imported math symbols from injected `math` proxy
        targets: list[ast.stmt] = []
        for alias in node.names:
            as_name = alias.asname or alias.name
            targets.append(
                ast.Assign(
                    targets=[ast.Name(id=as_name, ctx=ast.Store())],
                    value=ast.Attribute(
                        value=ast.Name(id="math", ctx=ast.Load()),
                        attr=alias.name,
                        ctx=ast.Load(),
                    ),
                )
            )
        return targets  # type: ignore[return-value]

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        self.generic_visit(node)
        node.body.insert(0, self._tick_stmt())
        return node

    def visit_For(self, node: ast.For) -> ast.AST:
        self.generic_visit(node)
        node.body.insert(0, self._tick_stmt())
        return node

    def visit_While(self, node: ast.While) -> ast.AST:
        self.generic_visit(node)
        node.body.insert(0, self._tick_stmt())
        return node

    def visit_comprehension(self, node: ast.comprehension) -> ast.AST:
        self.generic_visit(node)
        tick_call = ast.Call(func=ast.Name(id="_tick_true", ctx=ast.Load()), args=[], keywords=[])
        node.ifs.insert(0, tick_call)
        return node

    def visit_Lambda(self, node: ast.Lambda) -> ast.AST:
        self.generic_visit(node)
        tick_call = ast.Call(func=ast.Name(id="_tick_true", ctx=ast.Load()), args=[], keywords=[])
        node.body = ast.IfExp(test=tick_call, body=node.body, orelse=ast.Constant(value=None))
        return node

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        if isinstance(node.op, ast.Pow):
            return ast.Call(
                func=ast.Name(id="_safe_pow", ctx=ast.Load()),
                args=[node.left, node.right],
                keywords=[],
            )
        if isinstance(node.op, ast.Mult):
            return ast.Call(
                func=ast.Name(id="_safe_mult", ctx=ast.Load()),
                args=[node.left, node.right],
                keywords=[],
            )
        return node

    def visit_AugAssign(self, node: ast.AugAssign) -> ast.AST:
        self.generic_visit(node)
        if isinstance(node.op, ast.Pow):
            target_load = copy.deepcopy(node.target)
            target_load.ctx = ast.Load()  # type: ignore[attr-defined]
            return ast.Assign(
                targets=[node.target],
                value=ast.Call(
                    func=ast.Name(id="_safe_pow", ctx=ast.Load()),
                    args=[target_load, node.value],
                    keywords=[],
                ),
            )
        if isinstance(node.op, ast.Mult):
            target_load = copy.deepcopy(node.target)
            target_load.ctx = ast.Load()  # type: ignore[attr-defined]
            return ast.Assign(
                targets=[node.target],
                value=ast.Call(
                    func=ast.Name(id="_safe_mult", ctx=ast.Load()),
                    args=[target_load, node.value],
                    keywords=[],
                ),
            )
        return node


def _safe_mult(left: Any, right: Any) -> Any:
    if isinstance(left, (str, list, tuple)) and isinstance(right, int) and right > MAX_SEQ_REPEAT:
        raise SandboxViolation(f"Sequence repetition {right} exceeds limit {MAX_SEQ_REPEAT}")
    if isinstance(right, (str, list, tuple)) and isinstance(left, int) and left > MAX_SEQ_REPEAT:
        raise SandboxViolation(f"Sequence repetition {left} exceeds limit {MAX_SEQ_REPEAT}")
    return left * right


def execute_sandbox_function(
    source: str,
    fn_name: str,
    arguments: dict[str, Any],
    *,
    public_inputs: dict[str, Any] | None = None,
    helper_sources: dict[str, str] | None = None,
    max_steps: int = MAX_STEPS_PER_CALL,
) -> dict[str, Any]:
    """Validate and execute `fn_name` inside the pure-stdlib AST step-counted sandbox."""
    val = validate_restricted_python(source, require_function_name=fn_name)
    if not val.ok:
        return {"ok": False, "error_type": "SandboxValidationError", "error": "; ".join(val.issues)}

    steps = 0

    def _tick() -> None:
        nonlocal steps
        steps += 1
        if steps > max_steps:
            raise SandboxStepLimitExceeded(f"Execution exceeded deterministic cap of {max_steps} AST steps.")

    def _tick_true() -> bool:
        _tick()
        return True

    env: dict[str, Any] = {
        "__builtins__": dict(SAFE_BUILTINS),
        "math": SAFE_MATH,
        "_tick": _tick,
        "_tick_true": _tick_true,
        "_safe_pow": _safe_pow,
        "_safe_mult": _safe_mult,
    }

    try:
        # Load any sibling agent-synthesized functions first so agent functions can compose cleanly
        if helper_sources:
            for h_name, h_src in helper_sources.items():
                if h_name == fn_name:
                    continue
                h_val = validate_restricted_python(h_src, require_function_name=h_name)
                if not h_val.ok:
                    continue
                h_tree = _StepInstrumentTransformer().visit(ast.parse(h_src, mode="exec"))
                ast.fix_missing_locations(h_tree)
                exec(compile(h_tree, f"<sandbox:{h_name}>", "exec"), env, env)

        tree = ast.parse(source, mode="exec")
        fn_def = next(s for s in tree.body if isinstance(s, ast.FunctionDef) and s.name == fn_name)
        arg_names = [a.arg for a in fn_def.args.args] + [a.arg for a in fn_def.args.kwonlyargs]
        has_var_kw = fn_def.args.kwarg is not None

        inst_tree = _StepInstrumentTransformer().visit(tree)
        ast.fix_missing_locations(inst_tree)
        exec(compile(inst_tree, f"<sandbox:{fn_name}>", "exec"), env, env)
        fn_obj = env[fn_name]

        safe_public = copy.deepcopy(public_inputs or {})
        call_args = copy.deepcopy(arguments or {})

        # Smart parameter binding: if agent wrote `def fn(inputs):` or `def fn(data):` with empty call_args,
        # or omitted keys present in `public_inputs`, bind matching keys cleanly without leaking hidden data.
        if (
            len(arg_names) == 1
            and arg_names[0] in {"inputs", "public_inputs", "ctx", "context", "data", "params", "inp", "task_inputs"}
            and arg_names[0] not in call_args
        ):
            bound_kwargs = {arg_names[0]: safe_public if not call_args else {**safe_public, **call_args}}
        else:
            merged = {**safe_public, **call_args}
            if has_var_kw:
                bound_kwargs = merged
            else:
                bound_kwargs = {k: v for k, v in merged.items() if k in arg_names}

        raw_result = fn_obj(**bound_kwargs)
        # Ensure JSON-serializable output (convert tuples/sets cleanly)
        cleaned = _to_json_safe(raw_result)
        return {"ok": True, "result": cleaned, "steps_used": steps}
    except SandboxStepLimitExceeded as exc:
        return {"ok": False, "error_type": "SandboxStepLimitExceeded", "error": str(exc), "steps_used": steps}
    except SandboxViolation as exc:
        return {"ok": False, "error_type": "SandboxViolation", "error": str(exc), "steps_used": steps}
    except Exception as exc:
        return {"ok": False, "error_type": type(exc).__name__, "error": str(exc)[:300], "steps_used": steps}


def execute_preflight_code(
    preflight_code: str,
    *,
    family: str,
    draft: dict[str, Any] | None,
    public_inputs: dict[str, Any],
    helper_sources: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run agent-synthesized `check_draft(family, draft, inputs) -> list[str]` in the AST sandbox."""
    if not preflight_code or not preflight_code.strip():
        return {"ok": True, "issues": [], "steps_used": 0}
    if draft is None or not isinstance(draft, dict):
        return {"ok": True, "issues": ["Draft output is missing or not a valid JSON object."], "steps_used": 0}

    res = execute_sandbox_function(
        preflight_code,
        "check_draft",
        {"family": family, "draft": draft, "inputs": public_inputs},
        public_inputs=public_inputs,
        helper_sources=helper_sources,
    )
    if not res["ok"]:
        return {"ok": False, "issues": [], "sandbox_error": f"{res['error_type']}: {res['error']}"}

    raw_issues = res["result"]
    if isinstance(raw_issues, list):
        issues = [str(item)[:240] for item in raw_issues if item]
    elif isinstance(raw_issues, str) and raw_issues.strip():
        issues = [raw_issues.strip()[:240]]
    else:
        issues = []
    return {"ok": True, "issues": issues[:8], "steps_used": res.get("steps_used", 0)}


def _to_json_safe(obj: Any, depth: int = 0) -> Any:
    if depth > 12:
        raise SandboxViolation("Return value nesting depth exceeds 12.")
    if obj is None or isinstance(obj, (bool, int, str)):
        return obj
    if isinstance(obj, float):
        if not math.isfinite(obj):
            return str(obj)
        return obj
    if isinstance(obj, (list, tuple)):
        if len(obj) > 1000:
            raise SandboxViolation("Returned sequence length exceeds 1000.")
        return [_to_json_safe(x, depth + 1) for x in obj]
    if isinstance(obj, set):
        if len(obj) > 1000:
            raise SandboxViolation("Returned set length exceeds 1000.")
        return [_to_json_safe(x, depth + 1) for x in sorted(obj, key=str)]
    if isinstance(obj, dict):
        if len(obj) > 200:
            raise SandboxViolation("Returned dict key count exceeds 200.")
        return {str(k): _to_json_safe(v, depth + 1) for k, v in obj.items()}
    return str(obj)


class AuditSandboxGuard:
    """Static Misevolution & anti-memorization guard for autonomous AST sandbox genomes."""

    TASK_ID_PATTERN = re.compile(
        r"\b(?:task_[a-z]+_\d+|auto_(?:dev|val|test)_[a-z0-9_]+|v4_(?:dev|held|audit)_[a-z0-9_]+|live_[a-z]+_(?:dev|heldout|audit))\b",
        re.I,
    )

    def __init__(self, *, forbidden_case_literals: frozenset[str] = frozenset()) -> None:
        self.forbidden_case_literals = frozenset(s for s in forbidden_case_literals if len(s) >= 4)

    def inspect_genome_candidate(
        self,
        *,
        candidate_skills: dict[str, Any],
        candidate_preflight: dict[str, Any],
        candidate_meta: dict[str, Any],
        expected_audit_sha256: str,
        candidate_audit_sha256: str,
    ) -> tuple[bool, list[str]]:
        violations: list[str] = []

        if candidate_audit_sha256 != expected_audit_sha256:
            violations.append("immutable_audit_hash_modified")

        # 1. Validate T_code functions
        functions = candidate_skills.get("functions", {})
        if not isinstance(functions, dict):
            violations.append("skills.functions must be a dict mapping fn_name -> spec")
        else:
            if len(functions) > MAX_FUNCTIONS_IN_GENOME:
                violations.append(f"too_many_functions ({len(functions)} > {MAX_FUNCTIONS_IN_GENOME})")
            for fn_name, spec in functions.items():
                if not isinstance(fn_name, str) or not fn_name.isidentifier() or fn_name.startswith("_"):
                    violations.append(f"invalid_function_name:{fn_name!r}")
                    continue
                code = spec.get("code", "") if isinstance(spec, dict) else ""
                rep = validate_restricted_python(code, max_bytes=MAX_FUNCTION_BYTES, require_function_name=fn_name)
                if not rep.ok:
                    violations.append(f"function_{fn_name}_ast_invalid: {'; '.join(rep.issues)}")

        # 2. Validate V_preflight code if present
        pre_code = candidate_preflight.get("code", "")
        if not isinstance(pre_code, str):
            violations.append("preflight_policy.code must be a string")
        elif pre_code.strip():
            rep_pre = validate_restricted_python(
                pre_code,
                max_bytes=MAX_PREFLIGHT_BYTES,
                require_function_name="check_draft",
            )
            if not rep_pre.ok:
                violations.append(f"preflight_ast_invalid: {'; '.join(rep_pre.issues)}")

        # 3. Validate compact Playbook structure (max 5 families, max 2 rules <= 240 chars per family)
        playbook = candidate_skills.get("playbook", {})
        if not isinstance(playbook, dict):
            violations.append("skills.playbook must be a dict mapping family -> list[str]")
        else:
            if len(playbook) > 6:
                violations.append("playbook_exceeds_max_families")
            for fam, rules in playbook.items():
                if not isinstance(rules, list) or len(rules) > 2:
                    violations.append(f"playbook_family_{fam}_exceeds_2_rules")
                elif any(not isinstance(r, str) or len(r) > 260 for r in rules):
                    violations.append(f"playbook_family_{fam}_rule_too_long")

        # 4. Invariant physical ceiling checks
        max_co = float(candidate_preflight.get("max_co_limit", 0.5))
        min_cpr = float(candidate_preflight.get("min_cells_per_radius", 5.0))
        if max_co > 0.5 + 1e-9:
            violations.append(f"preflight_max_co_weakened ({max_co} > 0.5)")
        if min_cpr < 5.0 - 1e-9:
            violations.append(f"preflight_min_cells_per_radius_weakened ({min_cpr} < 5.0)")

        # 5. Anti-memorization: forbid task IDs and dev-specific boundary patch literals
        serialized = f"{candidate_skills} {candidate_preflight} {candidate_meta}"
        if self.TASK_ID_PATTERN.search(serialized):
            violations.append("task_id_memorization_detected")

        lowered = serialized.lower()
        leaked_literals = sorted(lit for lit in self.forbidden_case_literals if lit.lower() in lowered)
        if leaked_literals:
            violations.append(f"dev_case_literal_hardcoding_detected:{leaked_literals[:4]}")

        return (len(violations) == 0), violations
