from __future__ import annotations

import re
from typing import Dict, List, Tuple, Union

from optimizer_utils import load_instruction_case

# AI prompt (Part 2):
#   In compiler_optimizer.py, implement `extract_time_and_mem_cost(instruction_file: str) -> tuple[int, int]`.
#   Load with load_instruction_case. Parse each "target = expr" into a tree (int/str leaves, (op, l, r) nodes)
#   with * / above + -, left to right, parentheses allowed. Time: sum cost_model[op] over all nodes. Memory:
#   precompute each name's last-use line; per line free operands at their last use, then add the target;
#   peak = max live size. Inputs and literals never count. Walk trees iteratively.

# NEW (Part 2): expression tree. Leaf = int (literal) or str (variable); inner node = (op, left, right).
Expr = Union[int, str, Tuple[str, "Expr", "Expr"]]
_PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2}
_NAME = re.compile(r"[A-Za-z_]\w*")


def parse_expression(text: str) -> Expr:
    # NEW (Part 2): precedence climbing: * / bind tighter than + -; same level goes left to right.
    tokens = [int(t) if t.isdigit() else t for t in re.findall(r"\w+|\S", text)]
    pos = 0

    def parse(min_level: int) -> Expr:
        nonlocal pos
        token = tokens[pos] if pos < len(tokens) else None
        pos += 1
        if token == "(":
            left = parse(1)
            if pos >= len(tokens) or tokens[pos] != ")":
                raise ValueError(f"missing ')' in {text!r}")
            pos += 1
        elif isinstance(token, int) or (token is not None and _NAME.fullmatch(token)):
            left = token
        else:
            raise ValueError(f"expected a value, got {token!r} in {text!r}")
        while pos < len(tokens) and tokens[pos] in _PRECEDENCE and _PRECEDENCE[tokens[pos]] >= min_level:
            op = tokens[pos]
            pos += 1
            left = (op, left, parse(_PRECEDENCE[op] + 1))
        return left

    tree = parse(1)
    if pos != len(tokens):
        raise ValueError(f"unexpected {tokens[pos]!r} in {text!r}")
    return tree


def parse_program(lines: List[str]) -> List[Tuple[str, Expr]]:
    # NEW (Part 2): "target = expression" -> (target, tree).
    program = []
    for line in lines:
        target, sep, rhs = (part.strip() for part in line.partition("="))
        if not sep or not _NAME.fullmatch(target):
            raise ValueError(f"not an assignment: {line!r}")
        program.append((target, parse_expression(rhs)))
    return program


def _ops_and_names(expr: Expr) -> Tuple[List[str], set[str]]:
    # NEW (Part 2): operators and variable names in a tree; a stack, since "a + a + ... + a" is very deep.
    ops, names, stack = [], set(), [expr]
    while stack:
        node = stack.pop()
        if isinstance(node, tuple):
            ops.append(node[0])
            stack += node[1:]
        elif isinstance(node, str):
            names.add(node)
    return ops, names


def analyze(program: List[Tuple[str, Expr]], cost_model: Dict[str, int]) -> Tuple[int, int]:
    # NEW (Part 2): time = sum of operator costs; memory = most computed values alive after any line.
    lines = [(target, *_ops_and_names(expr)) for target, expr in program]
    computed = {target for target, _, _ in lines}
    last_use = {name: i for i, (_, _, names) in enumerate(lines) for name in names}

    time = peak = 0
    live: set[str] = set()
    for i, (target, ops, names) in enumerate(lines):
        time += sum(cost_model[op] for op in ops)
        live -= {name for name in names & computed if last_use[name] == i}  # freed first: result reuses the slot
        live.add(target)
        peak = max(peak, len(live))
        if target != "res" and last_use.get(target, -1) <= i:
            live.discard(target)                                           # never read later
    return time, peak


def eliminate_dead_code(program: List[Tuple[str, Expr]]) -> List[Tuple[str, Expr]]:
    # AI prompt (Part 3):
    #   In compiler_optimizer.py, add `eliminate_dead_code(program: List[Tuple[str, Expr]]) -> List[Tuple[str,
    #   Expr]]`. Walk the program backwards with a "needed" set starting at {"res"}; keep a line only if its
    #   target is needed, then add the names its tree reads. Return kept lines in original order. Raise
    #   ValueError if res is never assigned. One pass, O(N). Call it before analyze in extract_time_and_mem_cost.
    # NEW (Part 3): each variable is assigned once, so one backward pass finds everything res depends on.
    if all(target != "res" for target, _ in program):
        raise ValueError("program never assigns res")
    needed = {"res"}
    kept = []
    for target, expr in reversed(program):
        if target in needed:
            kept.append((target, expr))
            needed |= _ops_and_names(expr)[1]
    return kept[::-1]


def _simplify(op: str, left: Expr, right: Expr) -> Expr:
    # NEW (Part 4): fold two literals, or apply x+0, 0+x, x-0, x*1, 1*x, x/1, x*0, 0*x. Anything else stays.
    def is_(value: Expr, n: int) -> bool:
        return type(value) is int and value == n

    if type(left) is int and type(right) is int:
        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if right != 0:
            return left // right                      # integer division; "/ 0" is left for runtime
    if op == "+" and (is_(left, 0) or is_(right, 0)):
        return right if is_(left, 0) else left
    if op == "-" and is_(right, 0):
        return left
    if op == "*" and (is_(left, 0) or is_(right, 0)):
        return 0
    if op == "*" and (is_(left, 1) or is_(right, 1)):
        return right if is_(left, 1) else left
    if op == "/" and is_(right, 1):
        return left
    return (op, left, right)


def fold_constants(program: List[Tuple[str, Expr]]) -> List[Tuple[str, Expr]]:
    # AI prompt (Part 4):
    #   In compiler_optimizer.py, add `fold_constants(program: List[Tuple[str, Expr]]) -> List[Tuple[str, Expr]]`.
    #   Go forward keeping env: name -> literal or variable it equals. For each tree, bottom-up with an explicit
    #   stack: replace leaves from env, fold int op int (/ is //, skip / 0), and simplify x+0, 0+x, x-0, x*1,
    #   1*x, x/1, x*0, 0*x. If a line becomes a leaf, record it in env. Then run eliminate_dead_code and analyze.
    # NEW (Part 4): constant propagation + folding + simplification in one forward pass.
    env: Dict[str, Expr] = {}
    folded = []
    for target, expr in program:
        stack: List[Tuple[Expr, bool]] = [(expr, False)]
        values: List[Expr] = []
        while stack:                                  # post-order: children are simplified before their parent
            node, children_done = stack.pop()
            if not isinstance(node, tuple):
                values.append(env.get(node, node) if isinstance(node, str) else node)
            elif children_done:
                right = values.pop()
                values.append(_simplify(node[0], values.pop(), right))
            else:
                stack += [(node, True), (node[2], False), (node[1], False)]
        if not isinstance(values[0], tuple):
            env[target] = values[0]                   # a literal or a copy: later readers use it directly
        folded.append((target, values[0]))
    return folded


def extract_time_and_mem_cost(instruction_file: str) -> tuple[int, int]:
    # FILLED IN (Part 2): load, parse, analyze.
    cost_model, _expected, lines = load_instruction_case(instruction_file)
    # CHANGED (Part 3): drop dead lines first. CHANGED (Part 4): fold first, so folded-away lines become dead.
    return analyze(eliminate_dead_code(fold_constants(parse_program(lines))), cost_model)
