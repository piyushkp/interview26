from __future__ import annotations

import random
from typing import Optional

from social_graph import Network


def is_valid_suggestion(network: Network, target_user: str, suggested_users: list[str]) -> bool:
    if not network.has_user(target_user):
        return False

    target = network.get_person(target_user)
    seen: set[str] = set()

    for candidate in suggested_users:
        # BUG FIX 1: the target was never compared with itself, and connections never holds the target.
        if candidate == target_user:
            return False
        if not network.has_user(candidate):
            return False
        if candidate in seen:
            return False
        if candidate in target.connections:
            return False
        seen.add(candidate)

    return True


def pick_random_suggestion(
    network: Network,
    target_user: str,
    rng: random.Random | None = None,
) -> Optional[str]:
    # FILLED IN: any user who isn't the target and isn't already a friend.
    if not network.has_user(target_user):
        return None
    friends = network.get_person(target_user).connections
    candidates = [u for u in network.all_user_ids() if u != target_user and u not in friends]
    if not candidates:
        return None
    return (rng or random.Random()).choice(candidates)


def recommendation_score(
    network: Network,
    target_user: str,
    candidate_user: str,
) -> int:
    # FILLED IN: invalid (self, friend, unknown user) scores 0; else count mutual friends.
    if not is_valid_suggestion(network, target_user, [candidate_user]):
        return 0
    a = network.get_person(target_user).connections
    b = network.get_person(candidate_user).connections
    return len(a & b)


def pick_best_suggestion_brute_force(
    network: Network,
    target_user: str,
) -> Optional[str]:
    # NEW: score every user with Part 3; highest score wins, smallest ID breaks ties.
    if not network.has_user(target_user):
        return None
    best: Optional[str] = None
    best_score = -1
    for user in network.all_user_ids():                     # sorted, so the first max is the smallest ID
        if not is_valid_suggestion(network, target_user, [user]):
            continue
        score = recommendation_score(network, target_user, user)
        if score > best_score:
            best, best_score = user, score
    return best


def pick_best_suggestion(
    network: Network,
    target_user: str,
) -> Optional[str]:
    # FILLED IN: count mutual friends by walking friends-of-friends; only they can score above 0.
    if not network.has_user(target_user):
        return None
    friends = network.get_person(target_user).connections
    mutual_counts: dict[str, int] = {}
    for friend in friends:
        for fof in network.get_person(friend).connections:
            if fof != target_user and fof not in friends:
                mutual_counts[fof] = mutual_counts.get(fof, 0) + 1
    if mutual_counts:
        return min(mutual_counts, key=lambda u: (-mutual_counts[u], u))
    # Nobody shares a friend: every valid user scores 0, so the smallest valid ID wins.
    return next((u for u in network.all_user_ids() if u != target_user and u not in friends), None)
