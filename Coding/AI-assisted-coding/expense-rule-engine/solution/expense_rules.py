from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from typing import Sequence


def amount_to_cents(amount_text: str) -> int:
    amount = Decimal(amount_text) * Decimal("100")
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def amount_exceeds(amount_text: str, threshold_usd: float) -> bool:
    # AI prompt (Part 1):
    #   In expense_rules.py, fix `amount_exceeds(amount_text: str, threshold_usd: float) -> bool`. It compares
    #   strings ("100.00" > "75" is False, "75.00" > "75" is True). Convert both to integer cents with the
    #   existing amount_to_cents (threshold via str(threshold_usd)) and return amount > threshold, strictly.
    #   Keep the signature; trip rules already use cents, so all rules agree.
    # BUG FIX 1 (Part 1): string comparison went character by character; compare integer cents instead.
    return amount_to_cents(amount_text) > amount_to_cents(str(threshold_usd))


def group_expenses_by_trip(expenses: Sequence[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for expense in expenses:
        grouped[expense["trip_id"]].append(expense)
    return grouped


class ExpenseRule:
    scope = "expense"

    def __init__(self, rule_id: str) -> None:
        self.rule_id = rule_id

    def matches(self, expense: dict[str, str]) -> bool:
        raise NotImplementedError


class TripRule:
    scope = "trip"

    def __init__(self, rule_id: str) -> None:
        self.rule_id = rule_id

    def matches_trip(self, trip_id: str, expenses: Sequence[dict[str, str]]) -> bool:
        raise NotImplementedError


class VendorTypeAmountLimitRule(ExpenseRule):
    def __init__(self, rule_id: str, vendor_type: str, amount_limit_usd: float) -> None:
        super().__init__(rule_id)
        self.vendor_type = vendor_type
        self.amount_limit_usd = amount_limit_usd

    def matches(self, expense: dict[str, str]) -> bool:
        return expense.get("vendor_type") == self.vendor_type and amount_exceeds(
            expense["amount_usd"],
            self.amount_limit_usd,
        )


class ExpenseTypeDisallowedRule(ExpenseRule):
    def __init__(self, rule_id: str, expense_type: str) -> None:
        super().__init__(rule_id)
        self.expense_type = expense_type

    def matches(self, expense: dict[str, str]) -> bool:
        return expense.get("expense_type") == self.expense_type


class ExpenseAmountLimitRule(ExpenseRule):
    def __init__(self, rule_id: str, amount_limit_usd: float) -> None:
        super().__init__(rule_id)
        self.amount_limit_usd = amount_limit_usd

    def matches(self, expense: dict[str, str]) -> bool:
        return amount_exceeds(expense["amount_usd"], self.amount_limit_usd)


class TripTotalLimitRule(TripRule):
    def __init__(self, rule_id: str, amount_limit_usd: float) -> None:
        super().__init__(rule_id)
        self.amount_limit_cents = amount_to_cents(str(amount_limit_usd))

    def matches_trip(self, trip_id: str, expenses: Sequence[dict[str, str]]) -> bool:
        total_cents = sum(amount_to_cents(
            expense["amount_usd"]) for expense in expenses)
        return total_cents > self.amount_limit_cents


class TripCategoryLimitRule(TripRule):
    def __init__(self, rule_id: str, expense_type: str, amount_limit_usd: float) -> None:
        super().__init__(rule_id)
        self.expense_type = expense_type
        self.amount_limit_cents = amount_to_cents(str(amount_limit_usd))

    def matches_trip(self, trip_id: str, expenses: Sequence[dict[str, str]]) -> bool:
        total_cents = sum(
            amount_to_cents(expense["amount_usd"])
            for expense in expenses
            if expense.get("expense_type") == self.expense_type
        )
        return total_cents > self.amount_limit_cents


# AI prompt (Part 4):
#   In expense_rules.py, add composable predicates: a Predicate base with `test(expense) -> bool` and a `cost`
#   estimate; FieldEqualsPredicate(field, value) (exact, missing field is False), AmountGreaterThanPredicate(limit)
#   via amount_exceeds, AndPredicate(*children), OrPredicate(*children) (raise ValueError if empty), and
#   NotPredicate(child). And/Or short-circuit and try children cheapest-first (predicates are pure, so order
#   can't change the answer). Add PredicateExpenseRule(rule_id, predicate) with scope "expense", so the engine
#   needs no change.


class Predicate:
    # NEW (Part 4): one yes/no question about an expense. `cost` is a rough relative price for ordering.
    cost = 1

    def test(self, expense: dict[str, str]) -> bool:
        raise NotImplementedError


class FieldEqualsPredicate(Predicate):
    # NEW (Part 4): exact, case-sensitive; a missing field is not equal.
    cost = 1

    def __init__(self, field: str, value: str) -> None:
        self.field = field
        self.value = value

    def test(self, expense: dict[str, str]) -> bool:
        return expense.get(self.field) == self.value


class AmountGreaterThanPredicate(Predicate):
    # NEW (Part 4): reuses the Part 1 comparison, so composite and simple rules agree on money.
    cost = 3                                            # parses a Decimal: a few times a dict lookup

    def __init__(self, amount_limit_usd: float) -> None:
        self.amount_limit_usd = amount_limit_usd

    def test(self, expense: dict[str, str]) -> bool:
        return amount_exceeds(expense["amount_usd"], self.amount_limit_usd)


class _Combined(Predicate):
    # NEW (Part 4): shared by And/Or. Children sorted cheapest first once, at build time.
    def __init__(self, *children: Predicate) -> None:
        if not children:
            raise ValueError(f"{type(self).__name__} needs at least one predicate")
        self.children = tuple(sorted(children, key=lambda child: child.cost))   # stable: ties keep order
        self.cost = sum(child.cost for child in children)


class AndPredicate(_Combined):
    def test(self, expense: dict[str, str]) -> bool:
        return all(child.test(expense) for child in self.children)    # stops at the first False


class OrPredicate(_Combined):
    def test(self, expense: dict[str, str]) -> bool:
        return any(child.test(expense) for child in self.children)    # stops at the first True


class NotPredicate(Predicate):
    def __init__(self, child: Predicate) -> None:
        self.child = child
        self.cost = child.cost

    def test(self, expense: dict[str, str]) -> bool:
        return not self.child.test(expense)


class PredicateExpenseRule(ExpenseRule):
    # NEW (Part 4): any predicate tree becomes an ordinary per-expense rule.
    def __init__(self, rule_id: str, predicate: Predicate) -> None:
        super().__init__(rule_id)
        self.predicate = predicate

    def matches(self, expense: dict[str, str]) -> bool:
        return self.predicate.test(expense)
