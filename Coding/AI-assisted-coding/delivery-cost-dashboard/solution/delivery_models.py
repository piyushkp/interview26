from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal  # CHANGED (Part 1): ROUND_HALF_UP


SECONDS_PER_HOUR = 3600
CENTS_PER_DOLLAR = Decimal("100")


def calculate_delivery_cost_cents(hourly_rate_usd: float, start_time: int, end_time: int) -> int:
    # AI prompt (Part 1):
    #   In delivery_models.py, fix `calculate_delivery_cost_cents(hourly_rate_usd: float, start_time: int,
    #   end_time: int) -> int`. duration // 3600 drops partial hours (90 min pays 1 h, 30 min pays 0), and int()
    #   floors fractional cents. Compute rate_cents * duration_seconds / 3600 in Decimal and round once to the
    #   nearest cent, half up. Keep the ValueError for end < start and the int-cents return.
    duration_seconds = end_time - start_time
    if duration_seconds < 0:
        raise ValueError("end_time must be >= start_time")

    hourly_rate_cents = Decimal(str(hourly_rate_usd)) * CENTS_PER_DOLLAR
    # BUG FIX 1 (Part 1): duration_seconds // 3600 kept whole hours only; divide by 3600 after multiplying.
    exact_cents = hourly_rate_cents * duration_seconds / SECONDS_PER_HOUR
    # BUG FIX 2 (Part 1): int() always rounded down; round once, to the nearest cent, half up.
    return int(exact_cents.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def cents_to_usd(amount_cents: int) -> float:
    return amount_cents / 100.0


@dataclass
class DeliveryRecord:
    driver_id: int
    start_time: int
    end_time: int
    payout_cents: int
    paid: bool = False
