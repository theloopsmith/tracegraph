"""Fee calculation for ledgerlite."""
from decimal import Decimal

from .money import round_cents


def compute_fee(amount):
    """Flat 1.5% processing fee, rounded to cents."""
    return round_cents(amount * Decimal("0.015"))
