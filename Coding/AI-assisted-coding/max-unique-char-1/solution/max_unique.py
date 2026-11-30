from __future__ import annotations

# CHANGED (original max_unique.py line 3) (Part 3): added Dict.
# Old code:
# from typing import Sequence, Set
from typing import Dict, List, Sequence, Set


# NEW: (Part 2) brute force, kept separate so later parts can cross-check against it.
# AI prompt: "In max_unique.py, add `maximize_unique_characters_brute_force(words:
# Sequence[str]) -> Set[str]`. Solve this with backtracking: for each word, try skipping it,
# then taking it only if it has no repeated character and shares none with the words picked so
# far, and undo the pick after exploring. Return the picked set with the most distinct
# characters, an empty set for no words, and raise TypeError if any word isn't a string."
# Brute force: backtracking over every subset. Time O(2^n * L), Space O(n + L).
# n = words, L = characters in the longest word.
def maximize_unique_characters_brute_force(words: Sequence[str]) -> Set[str]:
    for w in words:
        if not isinstance(w, str):
            raise TypeError(f"Every word must be a string, got {type(w).__name__}")

    candidates = [w for w in words if len(w) == len(set(w))]  # drop words like "aa"
    best: List[Set[str]] = [set()]
    best_score = [0]
    chosen: List[str] = []
    taken: Set[str] = set()

    def explore(i: int) -> None:
        if i == len(candidates):
            if len(taken) > best_score[0]:
                best_score[0], best[0] = len(taken), set(chosen)
            return
        explore(i + 1)                                        # skip word i
        word = candidates[i]
        if not taken.intersection(word):                      # take word i if it fits
            chosen.append(word)
            taken.update(word)
            explore(i + 1)
            taken.difference_update(word)                     # undo
            chosen.pop()

    explore(0)
    return best[0]


# NEW: (Part 3) branch and bound over word bitmasks; the brute force stays as the cross-check.
# AI prompt: "In max_unique.py, add `maximize_unique_characters_optimized(words: Sequence[str])
# -> Set[str]`; keep every public signature unchanged. The bottleneck is trying all 2^n subsets;
# cut it with branch-and-bound backtracking over one bitmask per distinct letter set, sorted
# largest first. Loop over the remaining masks and recurse only when taking one, prune when the
# letters covered plus all letters left can't beat the best, and stop once every letter is
# covered. Return an empty set for no words, raise TypeError for a non-string, and match the
# brute force's score."
# Optimized: branch and bound over distinct masks. Time O(2^m) worst case (set packing is
# NP-hard), far less with pruning; Space O(m + C), recursion depth at most C.
# m = distinct letter sets, C = distinct characters.
def maximize_unique_characters_optimized(words: Sequence[str]) -> Set[str]:
    for w in words:
        if not isinstance(w, str):
            raise TypeError(f"Every word must be a string, got {type(w).__name__}")

    bit: Dict[str, int] = {}                          # one bit per distinct character
    word_of_mask: Dict[int, str] = {}                 # one word per letter set: anagrams and
    for w in words:                                   # duplicates are interchangeable
        if w and len(w) == len(set(w)):
            mask = 0
            for ch in w:
                mask |= 1 << bit.setdefault(ch, len(bit))
            word_of_mask.setdefault(mask, w)

    masks = sorted(word_of_mask, key=lambda m: -bin(m).count("1"))   # biggest first
    reach = [0] * (len(masks) + 1)                    # reach[i] = letters in masks[i:]
    for i in range(len(masks) - 1, -1, -1):
        reach[i] = reach[i + 1] | masks[i]
    everything = bin(reach[0]).count("1")

    best_picks: List[int] = []
    best_score = 0
    picks: List[int] = []
    size = [bin(m).count("1") for m in masks]

    # Each call loops over the remaining masks and recurses only when it takes one, so the depth
    # is the number of picks (at most C), not the number of masks.
    def explore(i: int, used: int, score: int) -> None:
        nonlocal best_picks, best_score
        if score > best_score:
            best_picks, best_score = list(picks), score
        for j in range(i, len(masks)):
            if best_score == everything:
                return                                # every letter covered: can't do better
            if score + bin(reach[j] & ~used).count("1") <= best_score:
                return                                # bound: later j can reach even less
            if masks[j] & used:
                continue                              # clashes with a pick
            picks.append(masks[j])
            explore(j + 1, used | masks[j], score + size[j])
            picks.pop()                               # undo

    explore(0, 0, 0)
    return {word_of_mask[m] for m in best_picks}


# CHANGED (original max_unique.py lines 6-7): implemented. Part 2 used the brute force;
# Part 3 switched to the optimized version.
# Old code:
# def maximize_unique_characters(words: Sequence[str]) -> Set[str]:
#     raise NotImplementedError
def maximize_unique_characters(words: Sequence[str]) -> Set[str]:
    return maximize_unique_characters_optimized(words)
