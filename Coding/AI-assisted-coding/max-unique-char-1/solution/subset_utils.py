from __future__ import annotations

from typing import Sequence, Set, Tuple


def contains_repeated_chars(word: str) -> bool:
    return len(word) != len(set(word))


def count_distinct_chars(chosen: Set[str]) -> int:
    taken: set[str] = set()
    for w in chosen:
        taken |= set(w)
    return len(taken)


def validate_selection(words: Sequence[str], chosen: Set[str]) -> Tuple[bool, int]:
    if not chosen.issubset(set(words)):
        return False, 0

    # BUG FIX 1 (original subset_utils.py lines 21-32): each character was checked against its
    # own word (`ch in set(w)`, always true), so every non-empty selection was rejected. Check it
    # against the characters already taken instead, adding each one as we go, so a repeat inside
    # one word ("aa") and a repeat across words ("ab", "bc") are both caught. Coverage is the
    # number of distinct characters taken.
    # Old code:
    # taken: set[str] = set()
    # coverage = 0
    #
    # for w in chosen:
    #     for ch in w:
    #         if ch in set(w):
    #             return False, 0
    #
    #     taken |= set(w)
    #     coverage += len(w)
    #
    # return True, coverage
    # Time O(L), Space O(L). L = total characters in the chosen words.
    taken: set[str] = set()
    for w in chosen:
        for ch in w:
            if ch in taken:
                return False, 0
            taken.add(ch)

    return True, len(taken)
