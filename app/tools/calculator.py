import ast
import math
import operator

from pydantic import Field

from .registry import Args


class Calc(Args):
    expression: str = Field(min_length=1, max_length=160)


def calculate(_, a):
    binary = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Mod: operator.mod,
        ast.FloorDiv: operator.floordiv,
    }

    def visit(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            v = n.value
        elif isinstance(n, ast.BinOp) and type(n.op) in binary:
            v = binary[type(n.op)](visit(n.left), visit(n.right))
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            v = visit(n.operand) * (-1 if isinstance(n.op, ast.USub) else 1)
        else:
            raise ValueError
        if abs(v) > 1e30 or not math.isfinite(v):
            raise ValueError
        return v

    return {"value": visit(ast.parse(a["expression"], mode="eval").body)}
