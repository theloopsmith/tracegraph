"""Fee calculation for ledgerlite."""
from decimal import Decimal

from .money import round_cents


def compute_fee(amount):
    """Tiered fee: 1.5% on the first 1000, 1% on the remainder."""
    if amount <= Decimal("1000"):
        return round_cents(amount * Decimal("0.015"))
    return round_cents(
        Decimal("1000") * Decimal("0.015")
        + (amount - Decimal("1000")) * Decimal("0.01")
    )
