from __future__ import annotations

from typing import Dict, List, Tuple


DEFAULT_COSTS: Dict[str, int] = {
    "+": 1,
    "-": 1,
    "*": 5,
    "/": 5,
}


def load_instruction_case(instruction_file: str) -> Tuple[Dict[str, int], tuple[int, int], List[str]]:
    # AI prompt (Part 1):
    #   In optimizer_utils.py, fix `load_instruction_case(instruction_file: str) -> Tuple[Dict[str, int],
    #   tuple[int, int], List[str]]`. "# COST <op> <n>" lines are skipped as comments, and "# EXPECTED_* <n>"
    #   keeps only the last digit. For each "#" line, split after "#" and match exactly COST <op> <n>,
    #   EXPECTED_TIME <n>, EXPECTED_MEM <n>; parse the whole int; any other "#" line stays a comment. Start
    #   from a copy of DEFAULT_COSTS. Keep the signature.
    cost_model = dict(DEFAULT_COSTS)
    expected_time = 0
    expected_mem = 0
    program: List[str] = []

    with open(instruction_file, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue

            # BUG FIX 1: "# COST <op> <n>" lines were skipped as comments, so the defaults were always used.
            # BUG FIX 2: int(line[-1]) kept only the last digit ("18" -> 8); parse the whole last token.
            if line.startswith("#"):
                tokens = line[1:].split()
                if len(tokens) == 3 and tokens[0] == "COST" and tokens[1] in cost_model:
                    cost_model[tokens[1]] = int(tokens[2])
                elif len(tokens) == 2 and tokens[0] == "EXPECTED_TIME":
                    expected_time = int(tokens[1])
                elif len(tokens) == 2 and tokens[0] == "EXPECTED_MEM":
                    expected_mem = int(tokens[1])
                continue

            program.append(line)

    return cost_model, (expected_time, expected_mem), program
