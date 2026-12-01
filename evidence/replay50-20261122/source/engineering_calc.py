"""Bounded, read-only numerical expressions for clean-water engineering exports."""
import ast
import csv
import io
import json
import math
import operator

import numpy as np

GUIDE = """Return the requested JSON deliverable inside {"artifact":..., "witnesses":{...}}. In any numeric field, a string starting with = is a calculator expression executed before delivery. Arithmetic +,-,*,/ is elementwise on vectors; [1,2,3] forms a vector. Functions: col('file.csv','column' [, 'filterColumn','filterValue']), first(x), last(x), total(x), mean(x), low(x), high(x), abs(x), sqrt(x), trapz(y,t), round(x,digits). Use exact CSV filename/headers; direct expressions with numeric operands from any file also work. Optional witnesses map JSON pointers such as /amount to separately written arithmetic expressions (=...) for checking that field. A witness can share source measurements but should recalculate the quantity. Preserve requested filenames and output schema inside artifact."""


def evaluate(expression, files):
    if not isinstance(expression,str) or not expression.startswith("=") or len(expression)>1800:
        raise ValueError("invalid expression")
    tree = ast.parse(expression[1:], mode="eval")
    if sum(1 for _ in ast.walk(tree))>350:
        raise ValueError("expression too large")

    def column(filename, name, *where):
        if not isinstance(filename,str) or filename not in files or len(where) not in (0,2):
            raise ValueError("invalid CSV selection")
        reader = csv.DictReader(io.StringIO(files[filename]))
        data = [float(row[name]) for row in reader if not where or row[where[0]] == str(where[1])]
        if not 0<len(data)<=4096:
            raise ValueError("empty or oversized selection")
        return np.array(data)

    ops = {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}
    funcs = dict(col=column,first=lambda x:x[0],last=lambda x:x[-1],total=np.sum,mean=np.mean,
                 low=np.min,high=np.max,abs=np.abs,sqrt=np.sqrt,trapz=np.trapz,
                 round=lambda x,n=0: np.round(x,int(n)))

    def numeric(value):
        if not isinstance(value,(int,float,np.number,np.ndarray)):
            raise ValueError("numeric operand required")
        return value

    def visit(node):
        if isinstance(node,ast.Constant) and type(node.value) in (int,float,str):
            return node.value if isinstance(node.value,str) else float(node.value)
        if isinstance(node,ast.List) and len(node.elts)<=128:
            values = [visit(x) for x in node.elts]
            if not all(isinstance(x,float) for x in values):
                raise ValueError("expected a vector of numbers")
            return np.array(values)
        if isinstance(node,ast.UnaryOp) and type(node.op) in (ast.UAdd,ast.USub):
            value = numeric(visit(node.operand))
            return value if isinstance(node.op,ast.UAdd) else -value
        if isinstance(node,ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](numeric(visit(node.left)),numeric(visit(node.right)))
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in funcs and not node.keywords:
            args = [visit(x) for x in node.args]
            if node.func.id!="col":
                args = [numeric(x) for x in args]
            return funcs[node.func.id](*args)
        raise ValueError("unsupported syntax")
    with np.errstate(all="raise"):
        value=visit(tree.body)
    if not isinstance(value,(int,float,np.number)) or not math.isfinite(float(value)):
        raise ValueError("expected a finite scalar")
    return float(value)


def materialize(raw, files):
    errors,expressions,witnesses = [],{},{}
    def resolve(value, pointer):
        if isinstance(value,dict):
            return {k:resolve(v,pointer+"/"+k.replace("~","~0").replace("/","~1")) for k,v in value.items()}
        if isinstance(value,list):
            return [resolve(v,pointer+"/"+str(i)) for i,v in enumerate(value)]
        if isinstance(value,str) and value.startswith("="):
            expressions[pointer]=value
            try:
                return evaluate(value,files)
            except (ValueError,TypeError,KeyError,IndexError,ArithmeticError,SyntaxError) as exc:
                errors.append([pointer,type(exc).__name__])
                return None
        return value
    if not isinstance(raw,dict):
        return None,{}, {},[["","missing object"]]
    artifact=resolve(raw.get("artifact",raw),"")
    supplied=raw.get("witnesses",{})
    if isinstance(supplied,dict):
        for pointer,expr in supplied.items():
            try:
                witnesses[pointer]=evaluate(expr,files)
            except (ValueError,TypeError,KeyError,IndexError,ArithmeticError,SyntaxError):
                witnesses[pointer]=None
    return artifact,expressions,witnesses,errors


def verdict(artifact, witnesses, errors, checks):
    if not isinstance(artifact,dict):
        return False
    def leaves(value,pointer=""):
        if isinstance(value,dict):
            for k,v in value.items():
                yield from leaves(v,pointer+"/"+k.replace("~","~0").replace("/","~1"))
        elif isinstance(value,list):
            for i,v in enumerate(value):
                yield from leaves(v,pointer+"/"+str(i))
        elif type(value) in (float,int):
            yield pointer,value
    numbers=dict(leaves(artifact))
    def agrees(k):
        return type(witnesses.get(k)) in (float,int) and abs(witnesses[k]-numbers[k])<=max(.011,1e-6*abs(numbers[k]))
    tests={"object":True,"resolved":not errors and bool(artifact),
           "consistent":all(k in numbers and agrees(k) for k in witnesses),
           "covered":all(agrees(k) for k in numbers)}
    return all(tests[k] for k in checks)
