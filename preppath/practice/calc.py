"""A small, restricted calculator (our own code) for checking numerical answers.

The LLM writes a question's calculation as an expression, such as
"0.278 * 0.6 * 50 * 2.5" or "sqrt(Q / (pi * K))". We never run that text as
code. It is parsed into a syntax tree, and only these pieces are evaluated:

- numbers, + - * / ** and ^ (power), brackets, unary minus;
- the names given in `values` and the constants pi and e;
- a fixed list of maths functions (sqrt, log, exp, sin and so on).

Anything else (attribute access, indexing, calls to other names, strings,
comprehensions, lambdas) is refused with CalcError. Powers and lengths are
capped so an expression cannot run for long or build huge numbers.
"""

import ast
import math

from preppath import config

FUNCTIONS = {
    "sqrt": math.sqrt, "exp": math.exp, "log": math.log, "ln": math.log, "log10": math.log10,
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos,
    "atan": math.atan, "abs": abs, "min": min, "max": max,
}
CONSTANTS = {"pi": math.pi, "e": math.e}
MAX_POWER = 100  # largest exponent allowed
MAX_CHARS = 500


class CalcError(ValueError):
    """The expression is not allowed or cannot be evaluated."""


def evaluate(expression: str, values: dict[str, float] | None = None) -> float:
    if len(expression) > MAX_CHARS:
        raise CalcError(f"expression longer than {MAX_CHARS} characters")
    names = {**CONSTANTS, **(values or {})}
    try:
        tree = ast.parse(expression.replace("^", "**"), mode="eval")
    except SyntaxError as error:
        raise CalcError(f"not a valid expression: {expression!r}") from error
    try:
        result = _value(tree.body, names)
    except (ArithmeticError, ValueError, TypeError) as error:
        if isinstance(error, CalcError):
            raise
        raise CalcError(f"cannot evaluate {expression!r}: {error}") from error
    if not math.isfinite(result):
        raise CalcError(f"{expression!r} is not a finite number")
    return float(result)


def close(answer: float, expected: float, tolerance: float | None = None) -> bool:
    """Whether a numerical answer is right, within a relative tolerance (config)."""
    tolerance = config.NUMERIC_TOLERANCE if tolerance is None else tolerance
    return math.isclose(answer, expected, rel_tol=tolerance, abs_tol=1e-9)


def _value(node: ast.AST, names: dict) -> float:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in names:
            raise CalcError(f"unknown name {node.id!r}")
        return names[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _value(node.operand, names)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left, right = _value(node.left, names), _value(node.right, names)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            if abs(right) > MAX_POWER:
                raise CalcError(f"power {right} is larger than {MAX_POWER}")
            return float(left) ** right
        raise CalcError(f"operator {type(node.op).__name__} is not allowed")
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        function = FUNCTIONS.get(node.func.id)
        if function is None:
            raise CalcError(f"function {node.func.id!r} is not allowed")
        return function(*(_value(a, names) for a in node.args))
    raise CalcError(f"{type(node).__name__} is not allowed in an expression")
