"""Dependency-DAG Restricted Python AST Sandbox for Chapter 4 v3.

Strictly zero domain calculation or OpenFOAM parsing functions are prewritten here.
All lexical parsers, physics solvers, and preflight verifiers are synthesized by the single agent.
Supports explicit `depends_on` DAG validation, cycle detection, and topological closure mounting.
"""
from __future__ import annotations

import ast
import copy
import math
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

MAX_FUNCTION_BYTES = 14000
MAX_FUNCTION_AST_NODES = 2800
MAX_FUNCTIONS_IN_GENOME = 16
MAX_VERIFIER_BYTES = 6000
MAX_STEPS_PER_CALL = 120000
MAX_EXPONENT_ABS = 1024
MAX_SEQ_REPEAT = 8192


class SandboxViolation(ValueError):
    """Raised when candidate code violates static AST safety or anti-memorization rules."""


class SandboxStepLimitExceeded(RuntimeError):
    """Raised when sandbox execution exceeds the deterministic AST step cap."""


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


class _ReadOnlyReProxy:
    """Read-only proxy exposing pure-stdlib regex matching for OpenFOAM dictionary/log lexical parsing."""

    _EXPORTED = MappingProxyType(
        {
            "search": re.search,
            "match": re.match,
            "findall": re.findall,
            "finditer": re.finditer,
            "sub": re.sub,
            "split": re.split,
            "escape": re.escape,
            "IGNORECASE": re.IGNORECASE,
            "I": re.I,
            "MULTILINE": re.MULTILINE,
            "M": re.M,
            "DOTALL": re.DOTALL,
            "S": re.S,
        }
    )

    def __getattr__(self, name: str) -> Any:
        if name in self._EXPORTED:
            return self._EXPORTED[name]
        raise AttributeError(f"re.{name} is not available in restricted sandbox")

    def __setattr__(self, name: str, value: Any) -> None:
        raise SandboxViolation("Mutating re module attributes is forbidden")


SAFE_RE = _ReadOnlyReProxy()
ALLOWED_RE_NAMES: frozenset[str] = frozenset(_ReadOnlyReProxy._EXPORTED.keys())


def _safe_pow(base: Any, exp: Any, mod: Any = None) -> Any:
    if isinstance(exp, (int, float)) and not isinstance(exp, bool):
        if not math.isfinite(float(exp)) or abs(float(exp)) > MAX_EXPONENT_ABS:
            raise SandboxViolation(f"Exponent {exp!r} exceeds sandbox limit {MAX_EXPONENT_ABS}")
    if mod is not None:
        return pow(base, exp, mod)
    return pow(base, exp)


def _safe_mult(left: Any, right: Any) -> Any:
    if isinstance(left, (str, list, tuple)) and isinstance(right, int) and right > MAX_SEQ_REPEAT:
        raise SandboxViolation(f"Sequence repetition {right} exceeds limit {MAX_SEQ_REPEAT}")
    if isinstance(right, (str, list, tuple)) and isinstance(left, int) and left > MAX_SEQ_REPEAT:
        raise SandboxViolation(f"Sequence repetition {left} exceeds limit {MAX_SEQ_REPEAT}")
    return left * right


def _safe_type(obj: Any) -> type[Any]:
    return type(obj)


SAFE_BUILTINS: MappingProxyType[str, Any] = MappingProxyType(
    {
        "abs": abs,
        "all": all,
        "any": any,
        "bool": bool,
        "chr": chr,
        "dict": dict,
        "divmod": divmod,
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
        "next": next,
        "ord": ord,
        "pow": _safe_pow,
        "range": range,
        "repr": repr,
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
        "StopIteration": StopIteration,
    }
)

ALLOWED_OBJECT_METHODS: frozenset[str] = frozenset(
    {
        # dict / set / list methods
        "get",
        "items",
        "keys",
        "values",
        "copy",
        "clear",
        "setdefault",
        "update",
        "pop",
        "append",
        "extend",
        "insert",
        "remove",
        "reverse",
        "sort",
        "add",
        "discard",
        "union",
        "intersection",
        "difference",
        "issubset",
        "issuperset",
        # str methods for raw OpenFOAM dictionary / probe / log lexical parsing
        "strip",
        "lstrip",
        "rstrip",
        "lower",
        "upper",
        "split",
        "rsplit",
        "splitlines",
        "partition",
        "rpartition",
        "startswith",
        "endswith",
        "replace",
        "join",
        "isdigit",
        "isalpha",
        "isalnum",
        "isspace",
        "isidentifier",
        "find",
        "rfind",
        "index",
        "rindex",
        "count",
        "format",
        # re.Match safe accessors
        "group",
        "groups",
        "start",
        "end",
        "span",
    }
)

ALLOWED_MATH_NAMES: frozenset[str] = frozenset(_ReadOnlyMathProxy._EXPORTED.keys())

ALLOWED_AST_NODES: tuple[type[ast.AST], ...] = (
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Return,
    ast.Delete,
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
    ast.Starred,
    ast.Name,
    ast.List,
    ast.Tuple,
    ast.Slice,
    ast.Load,
    ast.Store,
    ast.Del,
    ast.And,
    ast.Or,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.BitOr,
    ast.BitAnd,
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

    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                if alias.name not in {"math", "re"} or (alias.asname is not None and alias.asname != alias.name):
                    issues.append(f"Forbidden import '{alias.name}'; only `import math` and `import re` are allowed.")
        elif isinstance(stmt, ast.ImportFrom):
            if stmt.module not in {"math", "re"} or stmt.level != 0:
                issues.append(f"Forbidden from-import '{stmt.module}'; only `from math/re import ...` is allowed.")
            else:
                allowed_syms = ALLOWED_MATH_NAMES if stmt.module == "math" else ALLOWED_RE_NAMES
                for alias in stmt.names:
                    if alias.name not in allowed_syms or (alias.asname and alias.asname.startswith("_")):
                        issues.append(f"Unsupported {stmt.module} symbol '{alias.name}'.")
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
            elif isinstance(node.value, ast.Name) and node.value.id == "re":
                if node.attr not in ALLOWED_RE_NAMES:
                    issues.append(f"Unsupported re attribute `re.{node.attr}`.")
            elif node.attr not in ALLOWED_OBJECT_METHODS and node.attr not in ALLOWED_MATH_NAMES and node.attr not in ALLOWED_RE_NAMES:
                issues.append(f"Unsupported method/attribute `.{node.attr}`.")

    return ValidationReport(len(issues) == 0, tuple(fn_names), tuple(dict.fromkeys(issues)))


class _StepInstrumentTransformer(ast.NodeTransformer):
    """Rewrite `import math`, guard `**` and sequence `*`, and inject `_tick()` step counters."""

    def _tick_stmt(self) -> ast.stmt:
        return ast.Expr(value=ast.Call(func=ast.Name(id="_tick", ctx=ast.Load()), args=[], keywords=[]))

    def visit_Import(self, node: ast.Import) -> ast.AST:
        return ast.Pass()

    def visit_ImportFrom(self, node: ast.ImportFrom) -> ast.AST:
        targets: list[ast.stmt] = []
        mod_name = node.module or "math"
        for alias in node.names:
            as_name = alias.asname or alias.name
            targets.append(
                ast.Assign(
                    targets=[ast.Name(id=as_name, ctx=ast.Store())],
                    value=ast.Attribute(
                        value=ast.Name(id=mod_name, ctx=ast.Load()),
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


def _to_json_safe(obj: Any, depth: int = 0) -> Any:
    if depth > 14:
        raise SandboxViolation("Return value nesting depth exceeds 14.")
    if obj is None or isinstance(obj, (bool, int, str)):
        return obj
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else str(obj)
    if isinstance(obj, (list, tuple)):
        if len(obj) > 2000:
            raise SandboxViolation("Returned sequence length exceeds 2000.")
        return [_to_json_safe(x, depth + 1) for x in obj]
    if isinstance(obj, set):
        if len(obj) > 2000:
            raise SandboxViolation("Returned set length exceeds 2000.")
        return [_to_json_safe(x, depth + 1) for x in sorted(obj, key=str)]
    if isinstance(obj, dict):
        if len(obj) > 400:
            raise SandboxViolation("Returned dict key count exceeds 400.")
        return {str(k): _to_json_safe(v, depth + 1) for k, v in obj.items()}
    return str(obj)


# ============================================================================
# Innovation 1: Dependency-DAG Skill Library Validation & Topological Closure
# ============================================================================


def validate_skill_dag(functions: dict[str, dict[str, Any]]) -> tuple[bool, list[str], tuple[str, ...]]:
    """Validate acyclic `depends_on` edges, missing symbols, and topological order across all skills."""
    issues: list[str] = []
    if not isinstance(functions, dict):
        return False, ["skills.functions must be a dict"], ()
    if len(functions) > MAX_FUNCTIONS_IN_GENOME:
        issues.append(f"too_many_functions ({len(functions)} > {MAX_FUNCTIONS_IN_GENOME})")

    adj: dict[str, list[str]] = {}
    for fn_name, spec in sorted(functions.items()):
        if not isinstance(fn_name, str) or not fn_name.isidentifier() or fn_name.startswith("_"):
            issues.append(f"invalid_function_name:{fn_name!r}")
            continue
        if not isinstance(spec, dict):
            issues.append(f"spec_not_dict:{fn_name}")
            continue
        raw_deps = spec.get("depends_on", [])
        if not isinstance(raw_deps, (list, tuple)):
            issues.append(f"depends_on_not_list:{fn_name}")
            deps: list[str] = []
        else:
            deps = [str(d) for d in raw_deps if str(d).strip()]
        for dep in deps:
            if dep == fn_name:
                issues.append(f"self_dependency:{fn_name}")
            elif dep not in functions:
                issues.append(f"missing_dependency:{fn_name}->{dep}")
        adj[fn_name] = deps

        code = str(spec.get("code", ""))
        rep = validate_restricted_python(code, max_bytes=MAX_FUNCTION_BYTES, require_function_name=fn_name)
        if not rep.ok:
            issues.append(f"function_{fn_name}_ast_invalid: {'; '.join(rep.issues)}")

    # Cycle check via 3-color DFS (0=unvisited, 1=visiting, 2=done)
    state: dict[str, int] = {k: 0 for k in adj}
    topo_order: list[str] = []

    def dfs(node: str, stack: list[str]) -> None:
        state[node] = 1
        for dep in adj.get(node, []):
            if dep not in state:
                continue
            if state[dep] == 1:
                cycle_str = " -> ".join([*stack, dep])
                issues.append(f"skill_dag_cycle:{cycle_str}")
            elif state[dep] == 0:
                dfs(dep, [*stack, dep])
        state[node] = 2
        topo_order.append(node)

    for fn_name in sorted(adj):
        if state[fn_name] == 0:
            dfs(fn_name, [fn_name])

    return (len(issues) == 0), issues, tuple(topo_order)


def resolve_family_skill_closure(
    functions: dict[str, dict[str, Any]],
    family: str,
    *,
    allow_dag_composition: bool = True,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Return `(direct_skills, dependency_skills)` mounted for `family` in topological order.

    - `direct_skills`: functions with `spec.family in {family, 'shared'}`.
    - `dependency_skills`: transitive `depends_on` closure from other families when `allow_dag_composition=True`;
      empty when `allow_dag_composition=False` (for the `w/o DAG composition` single-factor ablation).
    """
    direct_names = [
        name
        for name, spec in sorted(functions.items())
        if isinstance(spec, dict) and spec.get("family", "") in {family, "shared"}
    ]
    if not allow_dag_composition:
        direct = {n: functions[n] for n in direct_names}
        return direct, {}

    visited: set[str] = set()
    ordered_deps: list[str] = []

    def visit(fn_name: str, is_root: bool) -> None:
        if fn_name in visited or fn_name not in functions:
            return
        visited.add(fn_name)
        spec = functions[fn_name]
        for dep in spec.get("depends_on", []) or []:
            dep_str = str(dep)
            if dep_str in functions:
                visit(dep_str, False)
        if not is_root and fn_name not in direct_names:
            ordered_deps.append(fn_name)

    for root_fn in direct_names:
        visit(root_fn, True)

    direct = {n: functions[n] for n in direct_names}
    deps = {n: functions[n] for n in ordered_deps}
    return direct, deps


def execute_dag_skill(
    *,
    entry_fn: str,
    functions: dict[str, dict[str, Any]],
    family: str,
    arguments: dict[str, Any] | None,
    raw_files: dict[str, str],
    allow_dag_composition: bool = True,
    max_steps: int = MAX_STEPS_PER_CALL,
) -> dict[str, Any]:
    """Execute `entry_fn` with topological DAG dependencies loaded in a shared step-counted sandbox."""
    direct, deps = resolve_family_skill_closure(
        functions, family, allow_dag_composition=allow_dag_composition
    )
    mounted = {**deps, **direct}
    if entry_fn not in mounted:
        return {
            "ok": False,
            "error_type": "UnmountedSkillError",
            "error": f"Skill '{entry_fn}' is not mounted in the scope of family '{family}'.",
            "steps_used": 0,
        }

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
        "re": SAFE_RE,
        "_tick": _tick,
        "_tick_true": _tick_true,
        "_safe_pow": _safe_pow,
        "_safe_mult": _safe_mult,
    }

    try:
        # Compile dependencies first in topological order, then direct skills
        load_sequence = [*deps.keys(), *[k for k in direct.keys() if k != entry_fn], entry_fn]
        entry_tree: ast.Module | None = None
        for name in load_sequence:
            code = str(mounted[name].get("code", ""))
            rep = validate_restricted_python(code, max_bytes=MAX_FUNCTION_BYTES, require_function_name=name)
            if not rep.ok:
                return {
                    "ok": False,
                    "error_type": "SandboxValidationError",
                    "error": f"{name}: {'; '.join(rep.issues)}",
                    "steps_used": steps,
                }
            parsed = ast.parse(code, mode="exec")
            if name == entry_fn:
                entry_tree = copy.deepcopy(parsed)
            inst = _StepInstrumentTransformer().visit(parsed)
            ast.fix_missing_locations(inst)
            exec(compile(inst, f"<dag_skill:{name}>", "exec"), env, env)

        assert entry_tree is not None
        fn_def = next(s for s in entry_tree.body if isinstance(s, ast.FunctionDef) and s.name == entry_fn)
        arg_names = [a.arg for a in fn_def.args.args] + [a.arg for a in fn_def.args.kwonlyargs]
        has_var_kw = fn_def.args.kwarg is not None

        safe_files = copy.deepcopy(raw_files)
        call_args = copy.deepcopy(arguments or {})

        # Bind `raw_files` / `files` cleanly when function expects raw artifact bundle, plus explicit arguments
        if (
            len(arg_names) == 1
            and arg_names[0] in {"raw_files", "files", "artifacts", "case_files", "inputs"}
            and arg_names[0] not in call_args
        ):
            bound_kwargs = {arg_names[0]: safe_files}
        else:
            available = {"raw_files": safe_files, "files": safe_files, **call_args}
            if has_var_kw:
                bound_kwargs = available
            else:
                bound_kwargs = {k: v for k, v in available.items() if k in arg_names}

        raw_result = env[entry_fn](**bound_kwargs)
        return {
            "ok": True,
            "result": _to_json_safe(raw_result),
            "steps_used": steps,
            "mounted_dependencies": list(deps.keys()),
        }
    except SandboxStepLimitExceeded as exc:
        return {"ok": False, "error_type": "SandboxStepLimitExceeded", "error": str(exc), "steps_used": steps}
    except SandboxViolation as exc:
        return {"ok": False, "error_type": "SandboxViolation", "error": str(exc), "steps_used": steps}
    except Exception as exc:
        return {"ok": False, "error_type": type(exc).__name__, "error": str(exc)[:320], "steps_used": steps}


class AntiMemorizationGuard:
    """Static guard blocking task-ID leakage, benchmark scene hardcoding, or AST violations."""

    TASK_ID_PATTERN = re.compile(
        r"\b(?:v3_(?:train|dev|test|real)_[a-z0-9_]+|auto_(?:dev|val|test)_[a-z0-9_]+|task_[a-z]+_\d+)\b",
        re.I,
    )

    def __init__(self, *, forbidden_literals: frozenset[str] = frozenset()) -> None:
        self.forbidden_literals = frozenset(s for s in forbidden_literals if len(s) >= 5)

    def inspect(
        self,
        *,
        skills: dict[str, Any],
        verifiers: dict[str, Any],
        expected_audit_sha256: str,
        candidate_audit_sha256: str,
    ) -> tuple[bool, list[str]]:
        violations: list[str] = []
        if candidate_audit_sha256 != expected_audit_sha256:
            violations.append("immutable_audit_hash_modified")

        fns = skills.get("functions", {})
        dag_ok, dag_issues, _ = validate_skill_dag(fns)
        if not dag_ok:
            violations.extend(dag_issues)

        playbook = skills.get("playbook", {})
        if not isinstance(playbook, dict):
            violations.append("playbook_must_be_dict")
        else:
            for fam, rules in playbook.items():
                if not isinstance(rules, list) or len(rules) > 4:
                    violations.append(f"playbook_{fam}_exceeds_4_rules")
                elif any(not isinstance(r, str) or len(r) > 360 for r in rules):
                    violations.append(f"playbook_{fam}_rule_too_long")

        if not isinstance(verifiers, dict):
            violations.append("verifiers_must_be_dict")
        else:
            for fam, v_spec in verifiers.items():
                code = v_spec.get("code", "") if isinstance(v_spec, dict) else str(v_spec)
                if code.strip():
                    rep = validate_restricted_python(
                        code,
                        max_bytes=MAX_VERIFIER_BYTES,
                        require_function_name="check_family_output",
                    )
                    if not rep.ok:
                        violations.append(f"verifier_{fam}_ast_invalid: {'; '.join(rep.issues)}")

        serialized = f"{skills} {verifiers}"
        if self.TASK_ID_PATTERN.search(serialized):
            violations.append("task_id_memorization_detected")

        lowered = serialized.lower()
        leaked = sorted(lit for lit in self.forbidden_literals if lit.lower() in lowered)
        if leaked:
            violations.append(f"case_literal_hardcoding_detected:{leaked[:4]}")

        return (len(violations) == 0), violations
