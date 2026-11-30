# NEW: imports, cost model and shared helpers.
# Variables: L = program lines, n = operator nodes in a line, k = terms in one normal form.
import ast
import operator
from fractions import Fraction
from math import gcd, lcm

# NEW: weights are not shown in the screenshots; derived from the expected totals. test_1/test_2: + is 1;
# test_2_opt: each line is 1; test_6_opt: * is 4; test_1: - plus / is 7, split as - 1 and / 6.
OP_COST = {ast.Add: 1, ast.Sub: 1, ast.Mult: 4, ast.Div: 6}
ASSIGN_COST = 1
RESULT_VAR = "result"
_FOLD = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_ALLOWED = (ast.Expression, ast.Name, ast.Constant, ast.expr_context)
MAX_REPEAT = 5  # x * c as c - 1 additions only pays off for c <= 5 when * costs 4 and + costs 1


def parse_program(file_name):
    """
    Reads a file and returns a list of operation strings (one per line, stripped).
    """
    with open(file_name) as f:
        return [line.strip() for line in f if line.strip()]


# CHANGED (original compiler.py lines 18-19): implemented the TODO stub.
# Old code:
#     # TODO implement this function
#     return 0, 0
def evaluate_operations_cost(operations):
    """
    Computes the total cost of a program given a list of operation strings
    Args:
        operations (list[str]): List of operation strings.
    Returns:
        int: Total cost of all operations.
        int: Total memory cost (temporary variables)
    """
    # One pass: price every line and operator, count distinct temporaries. Time O(L·n), Space O(L)
    runtime = 0
    temporaries = set()
    for line in operations:  # O(L) lines
        target, expr = _split_assignment(line)
        runtime += ASSIGN_COST + _expression_cost(expr)
        if target != RESULT_VAR:
            temporaries.add(target)
    return runtime, len(temporaries)


# CHANGED (original compiler.py lines 30-31): implemented the TODO stub.
# Old code:
#     # TODO implement this function
#     return instructions
def optimize_instructions(instructions):
    """
    Optimizes instruction set in terms of memory and runtime
    Args:
        operations (list[str]): List of operation strings.
    Returns:
        list[str]: Optimized set of instructions
    """
    # AI prompt: "In compiler.py, implement `optimize_instructions(instructions)` and keep its signature.
    # Naive inlining copies a reused temp each time and misses like terms; make it O(L·k). Do a forward
    # symbolic pass: each temp is a dict {sorted factors: Fraction coefficient}, () for the constant. A sum
    # inside a product, or any division unless both sides are numbers, becomes one opaque factor. Emit one
    # result line, equal in value to naive."
    # Optimized: symbolic forward pass to a sum-of-products normal form. Time O(L·k log k), Space O(V·k)
    # where V = distinct names assigned.
    env = {}
    for line in instructions:  # O(L) lines, each merges at most O(k) terms
        target, expr = _split_assignment(line)
        env[target] = _to_form(ast.parse(expr, mode="eval").body, env)
    if RESULT_VAR not in env:
        raise ValueError(f"program never assigns {RESULT_VAR!r}")
    return [f"{RESULT_VAR} = {_emit(env[RESULT_VAR])}"]


# NEW: baseline optimizer, kept to compare against optimize_instructions in tests and benchmarks.
# AI prompt: "In compiler.py, add `optimize_instructions_naive(instructions)` returning one line. Use forward
# substitution with ast: replace each temp name by the tree it was last assigned, and fold an operator when
# both sides are numbers, except division by zero. Lines result never reads drop out. Return
# ["result = <unparsed tree>"], and raise ValueError if result is never assigned."
# Naive inline: substitute trees and fold numbers. Time O(L·n) to build, but printing is O(output),
# which doubles every time a temp is used twice.
def optimize_instructions_naive(instructions):
    env = {}
    for line in instructions:  # O(L) lines; trees are shared, not copied
        target, expr = _split_assignment(line)
        env[target] = _inline(ast.parse(expr, mode="eval").body, env)
    if RESULT_VAR not in env:
        raise ValueError(f"program never assigns {RESULT_VAR!r}")
    return [f"{RESULT_VAR} = {ast.unparse(env[RESULT_VAR])}"]


# NEW: splits "target = expr" and rejects anything else. Time O(line length)
def _split_assignment(line):
    target, sep, expr = line.partition("=")
    target, expr = target.strip(), expr.strip()
    if not sep or not target.isidentifier() or not expr:
        raise ValueError(f"not an assignment: {line!r}")
    return target, expr


# NEW: sums operator weights over the tree; "-5" is a literal (free), "-x" costs like "0 - x". Time O(n)
def _expression_cost(expr):
    cost = 0
    for node in ast.walk(ast.parse(expr, mode="eval")):  # iterative, so long chains don't hit recursion limits
        if isinstance(node, ast.BinOp) and type(node.op) in OP_COST:
            cost += OP_COST[type(node.op)]
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            if isinstance(node.op, ast.USub) and not isinstance(node.operand, ast.Constant):
                cost += OP_COST[ast.Sub]
        elif isinstance(node, (ast.BinOp, ast.UnaryOp)) or not isinstance(node, (*_ALLOWED, ast.operator, ast.unaryop)):
            raise ValueError(f"unsupported syntax in {expr!r}")
    return cost


# NEW: naive inliner used by optimize_instructions_naive. Time O(n) per line
def _inline(node, env):
    if isinstance(node, ast.Name):
        return env.get(node.id, node)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        operand = _inline(node.operand, env)
        if isinstance(operand, ast.Constant):
            return ast.Constant(-operand.value if isinstance(node.op, ast.USub) else operand.value)
        return ast.UnaryOp(node.op, operand)
    if isinstance(node, ast.BinOp) and type(node.op) in OP_COST:
        left, right = _inline(node.left, env), _inline(node.right, env)
        both_numbers = isinstance(left, ast.Constant) and isinstance(right, ast.Constant)
        if both_numbers and not (isinstance(node.op, ast.Div) and right.value == 0):
            return ast.Constant(_FOLD[type(node.op)](left.value, right.value))
        return ast.BinOp(left, node.op, right)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node
    raise ValueError(f"unsupported syntax: {ast.unparse(node)}")


# NEW: a normal form is {factors: coefficient}. factors is a sorted tuple of factor strings (one product);
# () is the constant term. A factor is a variable name, or a parenthesised sum or division that stays opaque.
# Time O(n·k log k) per line: each operator merges two forms of up to k terms.
def _to_form(node, env):
    if isinstance(node, ast.Name):
        return env.get(node.id, {(node.id,): Fraction(1)})
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return _constant_form(Fraction(str(node.value)))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        form = _to_form(node.operand, env)
        return _scale(form, Fraction(-1)) if isinstance(node.op, ast.USub) else form
    if isinstance(node, ast.BinOp) and type(node.op) in OP_COST:
        left, right = _to_form(node.left, env), _to_form(node.right, env)
        if isinstance(node.op, ast.Add):
            return _add(left, right)
        if isinstance(node.op, ast.Sub):
            return _add(left, _scale(right, Fraction(-1)))
        if isinstance(node.op, ast.Mult):
            return _multiply(left, right)
        return _divide(left, right)
    raise ValueError(f"unsupported syntax: {ast.unparse(node)}")


# NEW: form helpers. A missing key means coefficient 0, so x - x leaves an empty dict (the value 0).
def _constant_form(value):
    return {(): value} if value else {}


def _constant_value(form):
    if not form:
        return Fraction(0)
    if len(form) == 1 and () in form:
        return form[()]
    return None


# NEW: merges like terms. Time O(min(|a|, |b|)) plus copying the larger form.
def _add(a, b):
    if len(a) < len(b):
        a, b = b, a
    total = dict(a)
    for factors, coef in b.items():  # O(|b|) dict merges
        value = total.get(factors, 0) + coef
        if value:
            total[factors] = value
        else:
            total.pop(factors, None)
    return total


def _scale(form, factor):
    return {factors: coef * factor for factors, coef in form.items()} if factor else {}


# NEW: a single product term splits into (coefficient, factors); anything else becomes one "(sum)" factor.
def _as_product(form):
    if len(form) == 1:
        ((factors, coef),) = form.items()
        if factors:
            return coef, factors
    return Fraction(1), (f"({_emit(form)})",)


# NEW: constants distribute; two non-constants multiply as products, so sums are not expanded.
def _multiply(a, b):
    const_a, const_b = _constant_value(a), _constant_value(b)
    if const_a is not None:
        return _scale(b, const_a)
    if const_b is not None:
        return _scale(a, const_b)
    coef_a, factors_a = _as_product(a)
    coef_b, factors_b = _as_product(b)
    return {tuple(sorted(factors_a + factors_b)): coef_a * coef_b}


# NEW: fold only number / non-zero number; anything else stays one opaque "(num / den)" factor.
# Division is a folding barrier: test_5_opt expects "var5 * 3000 / 10" (19), not "var5 * 300" (13).
# Division by a zero constant is never folded, so the program still fails the same way at runtime.
def _divide(a, b):
    const_a, const_b = _constant_value(a), _constant_value(b)
    if const_a is not None and const_b:
        return _constant_form(const_a / const_b)
    if const_a is not None:
        coef, numerator = Fraction(1), _group(_literal(const_a))
    else:
        coef, factors = _as_product(a)
        numerator = " * ".join(factors)
    if len(b) == 1 and next(iter(b.values())) == 1 and len(next(iter(b))) == 1:
        denominator = next(iter(b))[0]  # one bare variable or an already parenthesised factor
    else:
        denominator = _group(_emit(b))
    return {(f"({numerator} / {denominator})",): coef}


# NEW: prints a form, pulling out a common integer factor when that is cheaper. Time O(k log k)
def _emit(form):
    plain = _emit_terms(form)
    factored = _emit_factored(form)
    if factored is not None and _expression_cost(factored) < _expression_cost(plain):
        return factored
    return plain


# NEW: positive terms first, then one subtraction per negative term, constant last on its side.
def _emit_terms(form):
    constant = _constant_value(form)
    if constant is not None:
        return _literal(constant)
    positives, negatives = [], []
    for factors in sorted(key for key in form if key):  # O(k log k) for a stable output order
        coef = form[factors]
        if abs(coef) == 1 and coef > 0 and len(factors) == 1 and factors[0].startswith("("):
            positives.append(factors[0][1:-1])  # drop redundant outer parentheses in a + chain
            continue
        text = _scaled(" * ".join(factors), abs(coef))
        (positives if coef > 0 else negatives).append(text)
    constant = form.get((), Fraction(0))
    if constant > 0:
        positives.append(_literal(constant))
    elif constant < 0:
        negatives.append(_literal(-constant))
    head = " + ".join(positives) if positives else "0"
    return " - ".join([head] + [_group(text) for text in negatives])


def _emit_factored(form):
    terms = {factors: coef for factors, coef in form.items() if factors}
    if len(terms) < 2:
        return None
    common = Fraction(gcd(*(c.numerator for c in terms.values())), lcm(*(c.denominator for c in terms.values())))
    if common == 1:
        return None
    text = _scaled(f"({_emit({f: c / common for f, c in terms.items()})})", common)
    constant = form.get((), Fraction(0))
    if constant > 0:
        text += f" + {_literal(constant)}"
    elif constant < 0:
        text += f" - {_literal(-constant)}"
    return text


# NEW: base * coef for coef > 0; small integers become repeated additions when cheaper (x * 2 -> x + x).
def _scaled(base, coef):
    if coef == 1:
        return base
    if coef.denominator == 1:
        by_multiply = f"{base} * {coef.numerator}"
        if coef.numerator > MAX_REPEAT:
            return by_multiply
        by_adding = " + ".join([base] * coef.numerator)
        return min(by_multiply, by_adding, key=_expression_cost)  # tie keeps the multiply
    literal = _literal(coef)
    if "/" not in literal:
        return f"{base} * {literal}"
    return f"{base} / {coef.denominator}" if coef.numerator == 1 else f"{base} * {coef.numerator} / {coef.denominator}"


# NEW: exact number text: integer, finite decimal, or "p / q" for values like 1/3.
def _literal(value):
    if value.denominator == 1:
        return str(value.numerator)
    rest, places = value.denominator, 0
    while rest % 10 == 0 or rest % 2 == 0 or rest % 5 == 0:
        rest //= 10 if rest % 10 == 0 else (2 if rest % 2 == 0 else 5)
        places += 1
    if rest != 1:
        return f"{value.numerator} / {value.denominator}"
    digits = str(abs(value.numerator) * 10**places // value.denominator).rjust(places + 1, "0")
    return f"{'-' if value < 0 else ''}{digits[:-places]}.{digits[-places:]}".rstrip("0").rstrip(".")


def _group(text):
    if " " not in text:
        return text
    depth = 0
    for i, char in enumerate(text):  # already one "( ... )" group if the first "(" closes at the end
        depth += {"(": 1, ")": -1}.get(char, 0)
        if depth == 0:
            return text if i == len(text) - 1 and text[0] == "(" else f"({text})"
    return f"({text})"
