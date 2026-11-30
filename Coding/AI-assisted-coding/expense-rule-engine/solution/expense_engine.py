from __future__ import annotations

from expense_rules import group_expenses_by_trip

# AI prompt (Part 2):
#   In expense_engine.py, implement `evaluate_rules(rules: list[object], expenses: list[dict[str, str]]) ->
#   dict[str, dict[str, list[str]]]`. Return {"expense_violations": {expense_id: [rule_id, ...]},
#   "trip_violations": {}}: only expenses with at least one violation, expenses in input order, rule ids in
#   rule order. Run every rule whose scope is "expense" via rule.matches(expense). Raise ValueError on a
#   duplicate expense_id or rule_id, or a rule scope this part doesn't support. Don't mutate the inputs.

# AI prompt (Part 3):
#   In expense_engine.py, extend evaluate_rules to run rules with scope "trip". Group expenses with
#   group_expenses_by_trip (trips in first-seen order) and, for each trip, list the rule_ids whose
#   matches_trip(trip_id, trip_expenses) is True, in rule order. Put them in "trip_violations" keyed by trip_id,
#   only trips with a violation. Keep the expense section unchanged; still raise ValueError on other scopes.

# Return type (Part 2): {"expense_violations": {expense_id: [rule_id, ...]},
#                        "trip_violations":    {trip_id:    [rule_id, ...]}}
# Keyed by id so a reviewer can look up one expense; only violators appear; rule ids keep the rules' order.
# Part 3: two sections, not one dict, because trip ids and expense ids can collide (both "001" in the sample).


def evaluate_rules(rules: list[object], expenses: list[dict[str, str]]) -> dict[str, dict[str, list[str]]]:
    # FILLED IN (Part 2): every expense rule against every expense.
    rule_ids = [rule.rule_id for rule in rules]
    if len(set(rule_ids)) != len(rule_ids):
        raise ValueError(f"duplicate rule ids: {rule_ids}")    # violations would be ambiguous
    for rule in rules:
        if rule.scope not in ("expense", "trip"):      # CHANGED (Part 3): trip rules are supported now
            raise ValueError(f"rule {rule.rule_id!r} has unsupported scope {rule.scope!r}")
    expense_rules = [rule for rule in rules if rule.scope == "expense"]
    trip_rules = [rule for rule in rules if rule.scope == "trip"]   # NEW (Part 3)

    expense_violations: dict[str, list[str]] = {}
    for expense in expenses:
        expense_id = expense["expense_id"]
        if expense_id in expense_violations:
            raise ValueError(f"duplicate expense_id {expense_id!r}")
        expense_violations[expense_id] = [rule.rule_id for rule in expense_rules if rule.matches(expense)]

    # NEW (Part 3): each trip rule sees all of one trip's expenses at once.
    trip_violations: dict[str, list[str]] = {}
    if trip_rules:
        for trip_id, trip_expenses in group_expenses_by_trip(expenses).items():
            hits = [rule.rule_id for rule in trip_rules if rule.matches_trip(trip_id, trip_expenses)]
            if hits:
                trip_violations[trip_id] = hits
    return {
        "expense_violations": {eid: ids for eid, ids in expense_violations.items() if ids},
        "trip_violations": trip_violations,              # CHANGED (Part 3)
    }
