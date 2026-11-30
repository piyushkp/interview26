from __future__ import annotations

from functools import lru_cache  # CHANGED (Part 4)
from itertools import combinations  # CHANGED (Part 3)
from typing import Sequence

from hand_utils import FULL_DECK, HandSummary, parse_card, summarize_hand  # CHANGED (Part 2, 3)


PLAYER1 = "player1"
PLAYER2 = "player2"
TIE = "tie"
UNKNOWN = "unknown"
HAND_SIZE = 5


class HandCategoryEvaluator:
    category_rank: int = 0
    # NEW (Part 4): does the rule look at suits? Assume yes for unknown rules; the six built-ins say no, which
    # lets compare_partial_hands enumerate ranks instead of cards.
    uses_suits: bool = True

    def evaluate(self, summary: HandSummary) -> tuple[int, tuple[int, ...]] | None:
        raise NotImplementedError


def _rank_count_map(summary: HandSummary) -> dict[int, int]:
    return dict(summary.rank_counts)


class FourOfAKindEvaluator(HandCategoryEvaluator):
    uses_suits = False  # NEW (Part 4)
    category_rank = 6

    def evaluate(self, summary: HandSummary) -> tuple[int, tuple[int, ...]] | None:
        counts = _rank_count_map(summary)
        for rank, count in counts.items():
            if count == 4:
                kicker = max(other_rank for other_rank,
                             other_count in counts.items() if other_count == 1)
                return (self.category_rank, (rank, kicker))
        return None


class FullHouseEvaluator(HandCategoryEvaluator):
    uses_suits = False  # NEW (Part 4)
    category_rank = 5

    def evaluate(self, summary: HandSummary) -> tuple[int, tuple[int, ...]] | None:
        counts = _rank_count_map(summary)
        if sorted(counts.values()) == [2, 3]:
            trip_rank = max(
                rank for rank, count in counts.items() if count == 3)
            pair_rank = max(
                rank for rank, count in counts.items() if count == 2)
            return (self.category_rank, (trip_rank, pair_rank))
        return None


class ThreeOfAKindEvaluator(HandCategoryEvaluator):
    uses_suits = False  # NEW (Part 4)
    category_rank = 4

    def evaluate(self, summary: HandSummary) -> tuple[int, tuple[int, ...]] | None:
        counts = _rank_count_map(summary)
        if sorted(counts.values()) == [1, 1, 3]:
            trip_rank = max(
                rank for rank, count in counts.items() if count == 3)
            kickers = tuple(
                sorted((rank for rank, count in counts.items() if count == 1), reverse=True))
            return (self.category_rank, (trip_rank, *kickers))
        return None


class TwoPairEvaluator(HandCategoryEvaluator):
    uses_suits = False  # NEW (Part 4)
    category_rank = 3

    def evaluate(self, summary: HandSummary) -> tuple[int, tuple[int, ...]] | None:
        counts = _rank_count_map(summary)
        if sorted(counts.values()) == [1, 2, 2]:
            pair_ranks = tuple(
                sorted((rank for rank, count in counts.items() if count == 2), reverse=True))
            kicker = max(rank for rank, count in counts.items() if count == 1)
            return (self.category_rank, (*pair_ranks, kicker))
        return None


class OnePairEvaluator(HandCategoryEvaluator):
    uses_suits = False  # NEW (Part 4)
    category_rank = 2

    def evaluate(self, summary: HandSummary) -> tuple[int, tuple[int, ...]] | None:
        counts = _rank_count_map(summary)
        if sorted(counts.values()) == [1, 1, 1, 2]:
            pair_rank = max(
                rank for rank, count in counts.items() if count == 2)
            kickers = tuple(
                sorted((rank for rank, count in counts.items() if count == 1), reverse=True))
            return (self.category_rank, (pair_rank, *kickers))
        return None


class HighCardEvaluator(HandCategoryEvaluator):
    uses_suits = False  # NEW (Part 4)
    category_rank = 1

    def evaluate(self, summary: HandSummary) -> tuple[int, tuple[int, ...]] | None:
        return (self.category_rank, summary.sorted_ranks_desc)


# AI prompt (Part 2):
#   In card_hand.py, implement build_default_evaluators, `score_hand(hand: Sequence[str], evaluators:
#   Sequence[HandCategoryEvaluator] | None = None) -> tuple[int, tuple[int, ...]]`, compare_with_evaluators and
#   `compare_hands(hand1, hand2) -> str`. Require exactly HAND_SIZE cards; summarize with summarize_hand; try
#   evaluators from highest category_rank down and return the first match. Compare the (category, tiebreak)
#   tuples: PLAYER1, PLAYER2 or TIE. Don't reject a card that appears in both hands.


def build_default_evaluators() -> list[HandCategoryEvaluator]:
    # FILLED IN (Part 2): the rule list, strongest first. Precedence comes from category_rank, not list order.
    return [
        FourOfAKindEvaluator(),
        FullHouseEvaluator(),
        ThreeOfAKindEvaluator(),
        TwoPairEvaluator(),
        OnePairEvaluator(),
        HighCardEvaluator(),
    ]


# AI prompt (Part 4):
#   In card_hand.py, add `class RankingRules` built from a list of HandCategoryEvaluator. In __init__ sort by
#   category_rank (high first) once, raise ValueError on duplicate category_rank, and record whether any rule
#   uses_suits. Add score(hand) cached by the sorted card tuple (lru_cache, bounded) and compare(h1, h2). Make
#   score_hand, compare_with_evaluators, compare_hands and compare_partial_hands go through it; reuse one
#   RankingRules per evaluator list. compare_partial_hands takes optional evaluators and falls back to the
#   brute force when a rule uses suits. Keep every public signature working.


class RankingRules:
    # NEW (Part 4): an ordered, validated rule set with a score cache. Built once, reused for every comparison.
    def __init__(self, evaluators: Sequence[HandCategoryEvaluator], cache_size: int = 100_000) -> None:
        ranks = [rule.category_rank for rule in evaluators]
        if len(set(ranks)) != len(ranks):
            raise ValueError(f"two rules share a category_rank: {sorted(ranks)}")
        if not evaluators:
            raise ValueError("at least one rule is required")
        self.evaluators = tuple(sorted(evaluators, key=lambda rule: rule.category_rank, reverse=True))
        self.uses_suits = any(rule.uses_suits for rule in self.evaluators)
        self._score_sorted = lru_cache(maxsize=cache_size)(self._score_uncached)

    def _score_uncached(self, cards: tuple[str, ...]) -> tuple[int, tuple[int, ...]]:
        summary = summarize_hand(list(cards))
        for rule in self.evaluators:
            result = rule.evaluate(summary)
            if result is not None:
                return result
        raise ValueError("no rule matched the hand")

    def score(self, hand: Sequence[str]) -> tuple[int, tuple[int, ...]]:
        if len(hand) != HAND_SIZE:
            raise ValueError(f"a complete hand has {HAND_SIZE} cards, got {len(hand)}")
        return self._score_sorted(tuple(sorted(hand)))        # same cards in any order share one cache entry

    def compare(self, hand1: Sequence[str], hand2: Sequence[str]) -> str:
        return _outcome(self.score(hand1), self.score(hand2))


@lru_cache(maxsize=64)
def _rules_for(evaluators: tuple[HandCategoryEvaluator, ...]) -> RankingRules:
    # NEW (Part 4): one RankingRules (and cache) per evaluator list, so plain lists also get caching.
    return RankingRules(evaluators)


def _as_rules(evaluators: Sequence[HandCategoryEvaluator] | RankingRules | None) -> RankingRules:
    if evaluators is None:
        return DEFAULT_RULES
    if isinstance(evaluators, RankingRules):
        return evaluators
    return _rules_for(tuple(evaluators))


def score_hand(hand: Sequence[str], evaluators: Sequence[HandCategoryEvaluator] | None = None) -> tuple[int, tuple[int, ...]]:
    # FILLED IN (Part 2): (category, tiebreak ranks) from the strongest rule that matches.
    return _as_rules(evaluators).score(hand)                  # CHANGED (Part 4): sorted once, cached


def compare_with_evaluators(
    hand1: Sequence[str],
    hand2: Sequence[str],
    evaluators: Sequence[HandCategoryEvaluator],
) -> str:
    # FILLED IN (Part 2): tuples compare category first, then tiebreak ranks left to right.
    return _as_rules(evaluators).compare(hand1, hand2)        # CHANGED (Part 4)


def compare_hands(hand1: Sequence[str], hand2: Sequence[str]) -> str:
    # FILLED IN (Part 2): the default rules.
    return DEFAULT_RULES.compare(hand1, hand2)                # CHANGED (Part 4): no rebuild per call


# AI prompt (Part 3):
#   In card_hand.py, implement `compare_partial_hands(hand1: Sequence[str], hand2: Sequence[str], hand_size: int
#   = HAND_SIZE) -> str`. Missing cards come from one deck minus every known card; the two fills can't share a
#   copy. Rules ignore suits, so enumerate fills as rank multisets (<= 4 copies minus known). Score each fill
#   with score_hand; if min/max ranges force a result return it, else scan feasible pairs and return UNKNOWN as
#   soon as two outcomes differ. Also add compare_partial_hands_brute_force over real cards as a reference.


def _outcome(score1: tuple, score2: tuple) -> str:
    # NEW (Part 3): one place that turns two scores into a result.
    return PLAYER1 if score1 > score2 else PLAYER2 if score2 > score1 else TIE


def _check_partial(hand1: Sequence[str], hand2: Sequence[str], hand_size: int) -> list[str]:
    # NEW (Part 3): validate sizes and duplicates; return the unseen cards in deck order.
    if hand_size != HAND_SIZE:
        raise ValueError(f"the rules are defined for {HAND_SIZE}-card hands")
    for hand in (hand1, hand2):
        if len(hand) > hand_size:
            raise ValueError(f"hand has {len(hand)} cards, more than {hand_size}")
        if len({parse_card(card).text for card in hand}) != len(hand):
            raise ValueError("duplicate cards are not allowed")
    seen = {parse_card(card).text for card in (*hand1, *hand2)}
    return [card for card in FULL_DECK if card not in seen]


def compare_partial_hands_brute_force(
    hand1: Sequence[str],
    hand2: Sequence[str],
    hand_size: int = HAND_SIZE,
    evaluators: Sequence[HandCategoryEvaluator] | RankingRules | None = None,   # CHANGED (Part 4): any rule set
) -> str:
    # NEW (Part 3): every real-card fill of both hands from one deck; exact for any rules, but huge when cards
    # are missing (both hands empty: about 6.7 trillion pairs). Reference for tests.
    rules = _as_rules(evaluators)
    unseen = _check_partial(hand1, hand2, hand_size)
    outcomes: set[str] = set()
    for fill1 in combinations(unseen, hand_size - len(hand1)):
        rest = [card for card in unseen if card not in fill1]
        score1 = rules.score([*hand1, *fill1])
        for fill2 in combinations(rest, hand_size - len(hand2)):
            outcomes.add(_outcome(score1, rules.score([*hand2, *fill2])))
            if len(outcomes) > 1:
                return UNKNOWN
    return outcomes.pop()


def _rank_fills(available: dict[int, int], size: int, ranks: list[int], start: int = 0):
    # NEW (Part 3): every multiset of `size` ranks using at most available[r] copies of rank r.
    if size == 0:
        yield {}
        return
    for i in range(start, len(ranks)):
        rank = ranks[i]
        for take in range(min(size, available[rank]), 0, -1):
            for rest in _rank_fills(available, size - take, ranks, i + 1):
                yield {rank: take, **rest}


def compare_partial_hands(
    hand1: Sequence[str],
    hand2: Sequence[str],
    hand_size: int = HAND_SIZE,
    evaluators: Sequence[HandCategoryEvaluator] | RankingRules | None = None,   # CHANGED (Part 4): optional rule set
) -> str:
    # FILLED IN (Part 3): only ranks matter to the rules, so a fill is a rank multiset, not a set of cards.
    rules = _as_rules(evaluators)
    if rules.uses_suits:                                       # CHANGED (Part 4): the rank shortcut needs suit-blind rules
        return compare_partial_hands_brute_force(hand1, hand2, hand_size, rules)
    unseen = _check_partial(hand1, hand2, hand_size)
    by_rank: dict[int, list[str]] = {}
    for card in unseen:
        by_rank.setdefault(parse_card(card).rank, []).append(card)
    available = {rank: len(cards) for rank, cards in by_rank.items()}
    ranks = sorted(available)

    def scored_fills(hand: Sequence[str]):
        # Any unseen cards of those ranks will do, since suits don't matter; the pair check below uses counts.
        fills = []
        for fill in _rank_fills(available, hand_size - len(hand), ranks):
            cards = [card for rank, take in fill.items() for card in by_rank[rank][-take:]]
            fills.append((fill, rules.score([*hand, *cards])))
        return fills

    fills1, fills2 = scored_fills(hand1), scored_fills(hand2)
    low1, high1 = min(s for _, s in fills1), max(s for _, s in fills1)
    low2, high2 = min(s for _, s in fills2), max(s for _, s in fills2)
    if low1 > high2:
        return PLAYER1
    if high1 < low2:
        return PLAYER2
    if low1 == high1 == low2 == high2:
        return TIE

    # Ranges overlap: look for two feasible fill pairs (no rank used more than its copies) with different results.
    outcomes: set[str] = set()
    for fill1, score1 in fills1:
        for fill2, score2 in fills2:
            if all(fill1.get(rank, 0) + take <= available[rank] for rank, take in fill2.items()):
                outcomes.add(_outcome(score1, score2))
                if len(outcomes) > 1:
                    return UNKNOWN
    return outcomes.pop()


DEFAULT_RULES = RankingRules(build_default_evaluators())     # NEW (Part 4): built once at import
