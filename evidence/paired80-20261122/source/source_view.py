"""Read-only expressions over supplied clean-water CSVs; no Python eval or agent I/O."""
import ast
import csv
import io
import json
import math
import operator
from itertools import pairwise

from engineering_calc import materialize,verdict

OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}
CMP={ast.Eq:operator.eq,ast.NotEq:operator.ne,ast.Lt:operator.lt,ast.LtE:operator.le,
     ast.Gt:operator.gt,ast.GtE:operator.ge,ast.In:lambda x,y:x in y,ast.NotIn:lambda x,y:x not in y}
def trapz(y,x):
    if len(y)!=len(x) or len(x)<2:
        raise ValueError("invalid integration vectors")
    return sum((float(b)-float(a))*(float(u)+float(v))/2 for (a,b),(u,v) in zip(pairwise(x),pairwise(y)))


FUNCS=dict(float=float,int=int,len=len,abs=abs,sum=sum,min=min,max=max,round=round,
           sortnum=lambda rows,key:sorted(rows,key=lambda row:float(row[key])),trapz=trapz)
GUIDE="""Return a JSON source_rules array in an object with exactly the key source_rules. Each rule has exactly when (Boolean expression), let (ordered object of temporary variable names to expressions), accept (Boolean expression). Rules with false when are skipped; applicable rules must pass. Variables: files is a dictionary from each CSV filename to a list of row dictionaries (cell values are strings), raw_files maps supplied filenames to original text, documents maps JSON filenames to parsed JSON, settings is the read-only settings dictionary, contract is the public task description, a is the resolved artifact. Python expression subset: constants, names, indexing, lists, numeric + - * /, comparisons including in, and/or/not, if-else, single list comprehension with optional filters, abs/float/int/len/sum/min/max/round. No attributes, methods, assignment in expressions, generators, or imports. Use existence guards for unfamiliar source schemas. Do not modify task or improvement prompts. Up to four rules; empty array is permitted. Optional task witnesses are not required."""


def expr(text,env):
    if not isinstance(text,str) or not 0<len(text)<=1600:
        raise ValueError("expression length")
    tree=ast.parse(text,mode="eval")
    if sum(1 for _ in ast.walk(tree))>256:
        raise ValueError("expression size")
    budget=10000
    def visit(n,scope):
        nonlocal budget
        budget-=1
        if budget<0:
            raise ValueError("expression steps")
        if isinstance(n,ast.Constant) and type(n.value) in (str,int,float,bool,type(None)):
            return n.value
        if isinstance(n,ast.Name):
            return scope[n.id]
        if isinstance(n,ast.Subscript):
            return visit(n.value,scope)[visit(n.slice,scope)]
        if isinstance(n,ast.List):
            return [visit(e,scope) for e in n.elts]
        if isinstance(n,ast.ListComp) and len(n.generators)==1:
            g=n.generators[0]
            if not isinstance(g.target,ast.Name) or g.is_async:
                raise ValueError("comprehension target")
            seq=visit(g.iter,scope)
            if not isinstance(seq,list) or len(seq)>512:
                raise ValueError("comprehension input")
            out=[]
            for v in seq:
                inner={**scope,g.target.id:v}
                if all(visit(condition,inner) for condition in g.ifs):
                    out.append(visit(n.elt,inner))
            return out
        if isinstance(n,ast.BinOp) and type(n.op) in OPS:
            x,y=visit(n.left,scope),visit(n.right,scope)
            if any(type(val) not in (int,float) for val in (x,y)):
                raise ValueError("numeric operands")
            val=OPS[type(n.op)](float(x),float(y))
            if not math.isfinite(val): raise ValueError("nonfinite")
            return val
        if isinstance(n,ast.Compare):
            x=visit(n.left,scope)
            for op,r in zip(n.ops,n.comparators):
                y=visit(r,scope)
                if not CMP[type(op)](x,y): return False
                x=y
            return True
        if isinstance(n,ast.BoolOp):
            it=(bool(visit(v,scope)) for v in n.values)
            return all(it) if isinstance(n.op,ast.And) else any(it)
        if isinstance(n,ast.UnaryOp):
            val=visit(n.operand,scope)
            if isinstance(n.op,ast.Not): return not val
            if isinstance(n.op,ast.USub): return -float(val)
            if isinstance(n.op,ast.UAdd): return float(val)
        if isinstance(n,ast.IfExp):
            return visit(n.body if visit(n.test,scope) else n.orelse,scope)
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in FUNCS and not n.keywords:
            return FUNCS[n.func.id](*(visit(arg,scope) for arg in n.args))
        raise ValueError("unsupported expression")
    return visit(tree.body,env)


def validate(p):
    if not isinstance(p,dict) or set(p)!={"source_rules"}:
        raise ValueError("expected source_rules object")
    rules=p["source_rules"]
    if not isinstance(rules,list) or len(rules)>4:
        raise ValueError("expected at most four rules")
    for r in rules:
        if set(r)!={"when","let","accept"} or not isinstance(r["let"],dict) or len(r["let"])>12:
            raise ValueError("invalid rule layout")
        if any(not k.isidentifier() or k in {"files","raw_files","documents","settings","contract","a",*FUNCS} for k in r["let"]):
            raise ValueError("invalid binding")
        for s in [r["when"],*r["let"].values(),r["accept"]]:
            if not isinstance(s,str) or len(s)>1600:
                raise ValueError("invalid expression")
            ast.parse(s,mode="eval")


def review(case,policy):
    artifact,_,w,errors=materialize(case["raw"],case["files"])
    old=verdict(artifact,w,errors,policy["checks"])
    active=0
    if not old:
        return dict(passed=False,applicable=0,error=None)
    try:
        tables={k:list(csv.DictReader(io.StringIO(v))) for k,v in case["files"].items() if k.lower().endswith(".csv")}
        docs={k:json.loads(v) for k,v in case["files"].items() if k.lower().endswith(".json")}
        for rule in policy["source_rules"]:
            env=dict(a=artifact,settings=case["settings"],contract=case.get("contract",""),files=tables,documents=docs,raw_files=case["files"])
            match=expr(rule["when"],env)
            if type(match) is not bool: raise ValueError("guard must be boolean")
            if not match: continue
            active+=1
            for k,s in rule["let"].items():
                env[k]=expr(s,env)
            answer=expr(rule["accept"],env)
            if type(answer) is not bool: raise ValueError("rule must be boolean")
            if not answer: return dict(passed=False,applicable=active,error=None)
        return dict(passed=True,applicable=active,error=None)
    except (ValueError,TypeError,LookupError,ArithmeticError,SyntaxError) as exc:
        return dict(passed=False,applicable=active,error=type(exc).__name__)
