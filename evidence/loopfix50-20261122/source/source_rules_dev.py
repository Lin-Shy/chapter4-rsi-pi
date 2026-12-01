"""Offline proposal interface for development. The frozen evaluator supplies numerical semantics."""
import argparse
import ast
import csv
import io
import json
import keyword
from pathlib import Path

from engineering_calc import materialize
from source_view import CMP, FUNCS, GUIDE, OPS, expr, review

VERSION = "source-rules-dev-1"
ROOT_NAMES = {"a", "files", "raw_files", "documents", "settings", "contract"}
EXAMPLE = {"source_rules": [{
    "when": "'sample.csv' in files",
    "let": {"rows": "files['sample.csv']",
            "selected": "[float(r['litres']) for r in rows if r['run'] == settings['run']]"},
    "accept": "len(selected) == 1 and abs(a['amount'] - selected[0]) < 1e-8",
}]}
EXAMPLE_CASE = {"contract":"Read the selected clean-water sample volume in litres.",
                "settings":{"run":"A"}, "files":{"sample.csv":"run,litres\nB,3\nA,2\n"},
                "raw":{"artifact":{"amount":2}}}


class Issue(ValueError):
    def __init__(self, message, node=None):
        super().__init__(message)
        self.node = node


def inspect_node(node, scope):
    """Traverse every branch, including unselected guards and empty comprehensions."""
    if isinstance(node, ast.Constant) and type(node.value) in (str,int,float,bool,type(None)):
        return
    if isinstance(node, ast.Name):
        if node.id not in scope:
            raise Issue(f"Unknown name {node.id!r}; check the binding order and comprehension scope.", node)
        return
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Attribute):
            raise Issue(f"Method .{node.func.attr}() is unsupported. Guard optional keys with 'key' in mapping, then use mapping['key'].",node)
        if not isinstance(node.func, ast.Name) or node.func.id not in FUNCS:
            raise Issue("Unsupported function. Available functions: "+", ".join(sorted(FUNCS)),node)
        if node.keywords:
            raise Issue("Only positional arguments are supported.",node)
        arities={"abs":(1,1),"len":(1,1),"trapz":(2,2),"sortnum":(2,2),
                 "sum":(1,2),"round":(1,2),"int":(0,2),"float":(0,1),"min":(1,None),"max":(1,None)}
        lo,hi=arities[node.func.id]
        if len(node.args)<lo or (hi is not None and len(node.args)>hi):
            raise Issue("Invalid positional argument count for "+node.func.id,node)
        children=node.args
    elif isinstance(node, ast.ListComp):
        if len(node.generators)!=1:
            raise Issue("Use one list comprehension iterator.",node)
        g=node.generators[0]
        if not isinstance(g.target,ast.Name) or g.is_async:
            raise Issue("Use a single iterator variable.",node)
        inspect_node(g.iter,scope)
        inner=scope|{g.target.id}
        for child in [*g.ifs,node.elt]:
            inspect_node(child,inner)
        return
    elif isinstance(node,ast.List):
        children=node.elts
    elif isinstance(node,ast.Subscript):
        children=[node.value,node.slice]
    elif isinstance(node,ast.BinOp) and type(node.op) in OPS:
        children=[node.left,node.right]
    elif isinstance(node,ast.Compare) and all(type(op) in CMP for op in node.ops):
        children=[node.left,*node.comparators]
    elif isinstance(node,ast.BoolOp):
        children=node.values
    elif isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.Not,ast.UAdd,ast.USub)):
        children=[node.operand]
    elif isinstance(node,ast.IfExp):
        children=[node.test,node.body,node.orelse]
    else:
        raise Issue("Unsupported syntax: "+type(node).__name__,node)
    for child in children:
        inspect_node(child,scope)


def diagnose(path, source, scope):
    try:
        if not isinstance(source,str) or not 0<len(source)<=1600:
            raise Issue("Expected an expression of 1–1600 characters.")
        tree=ast.parse(source,mode="eval")
        if sum(1 for _ in ast.walk(tree))>256:
            raise Issue("Expression exceeds 256 AST nodes.")
        inspect_node(tree.body,scope)
    except SyntaxError as exc:
        return dict(path=path,expression=source,line=exc.lineno,column=exc.offset,message=exc.msg)
    except Issue as exc:
        node=exc.node
        return dict(path=path,expression=source,line=getattr(node,"lineno",None),
                    fragment=ast.get_source_segment(source,node) if node else None,message=str(exc))
    return None


def preflight(proposal):
    issues=[]
    if not isinstance(proposal,dict) or set(proposal)!={"source_rules"}:
        return [dict(path="$",message="Expected exactly the key source_rules.")]
    rules=proposal["source_rules"]
    if not isinstance(rules,list) or len(rules)>4:
        return [dict(path="source_rules",message="Expected a list of at most four rules.")]
    for i,r in enumerate(rules):
        path=f"source_rules[{i}]"
        if not isinstance(r,dict) or set(r)!={"when","let","accept"} or not isinstance(r["let"],dict) or len(r["let"])>12:
            issues.append(dict(path=path,message="Expected when, let (up to 12 ordered bindings), and accept."))
            continue
        scope=ROOT_NAMES.copy()
        for field,s in [("when",r["when"]),*(("let."+k,v) for k,v in r["let"].items()),("accept",r["accept"])]:
            if field.startswith("let."):
                k=field[4:]
                if not k.isidentifier() or keyword.iskeyword(k) or k in ROOT_NAMES or k in FUNCS:
                    issues.append(dict(path=path+"."+field,message="Invalid or reserved binding name."))
                    continue
            issue=diagnose(path+"."+field,s,scope)
            if issue:
                issues.append(issue)
            if field.startswith("let."):
                scope.add(k)
    return issues


def runtime_location(case,proposal):
    path="input"
    source=None
    try:
        artifact=materialize(case["raw"],case["files"])[0]
        tables={k:list(csv.DictReader(io.StringIO(v))) for k,v in case["files"].items() if k.lower().endswith(".csv")}
        docs={k:json.loads(v) for k,v in case["files"].items() if k.lower().endswith(".json")}
        for i,r in enumerate(proposal["source_rules"]):
            scope=dict(a=artifact,files=tables,raw_files=case["files"],documents=docs,
                       settings=case["settings"],contract=case.get("contract",""))
            for field,source in [("when",r["when"]),*(("let."+k,v) for k,v in r["let"].items()),("accept",r["accept"])]:
                path=f"source_rules[{i}].{field}"
                value=expr(source,scope)
                if field.startswith("let."):
                    scope[field[4:]]=value
                elif type(value) is not bool:
                    raise ValueError("Expected boolean")
                elif not value:
                    break
    except (ValueError,TypeError,LookupError,ArithmeticError,SyntaxError) as exc:
        return dict(path=path,expression=source,message=f"{type(exc).__name__}: {exc}")
    return dict(path=path,expression=source,message="Unclassified runtime error")


def check(proposal,case=None):
    issues=preflight(proposal)
    result=dict(version=VERSION,stage="preflight",issues=issues,verdict=None)
    if issues or case is None:
        return result
    result["stage"]="execution"
    output=review(case,{**proposal,"checks":["object","resolved"]})
    result["verdict"]=output
    if output["error"]:
        issues.append(runtime_location(case,proposal))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="cmd",required=True)
    subs.add_parser("guide")
    example=subs.add_parser("example")
    example.add_argument("part",choices=["proposal","case"])
    command=subs.add_parser("check")
    command.add_argument("proposal",type=Path)
    command.add_argument("--case",type=Path)
    args=parser.parse_args()
    if args.cmd=="guide":
        result=dict(version=VERSION,contract=GUIDE,functions=sorted(FUNCS),
                    additional_signatures=["sortnum(rows, 'numeric_column')","trapz(y_values, x_values)"],
                    limits={"rules":4,"bindings_per_rule":12,"characters_per_expression":1600,
                            "nodes_per_expression":256,"steps_per_expression":10000,"comprehension_input_rows":512},
                    lookup="Use mapping['key'] after a membership test. Method calls including .get(), range(), and generator expressions are unsupported.",
                    example=EXAMPLE)
    elif args.cmd=="example":
        result=EXAMPLE if args.part=="proposal" else EXAMPLE_CASE
    else:
        def load(p):
            return json.loads(p.read_text(encoding="utf-8-sig"))
        try:
            result=check(load(args.proposal),load(args.case) if args.case else None)
        except (OSError,UnicodeError,json.JSONDecodeError) as exc:
            result=dict(version=VERSION,stage="input",issues=[dict(path="$",message=str(exc))],verdict=None)
    print(json.dumps(result,ensure_ascii=True,indent=2))
    return int(bool(result.get("issues")))


if __name__=="__main__":
    raise SystemExit(main())
