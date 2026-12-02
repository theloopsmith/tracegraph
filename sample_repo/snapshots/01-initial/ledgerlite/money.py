"""Money helpers for ledgerlite."""
from decimal import Decimal, ROUND_HALF_UP


def round_cents(amount):
    """Round a Decimal amount to cents, half-up (commercial rounding)."""
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_amount(amount):
    """Format a Decimal amount as a dollar string, rounded to cents."""
    return f"${round_cents(amount):,.2f}"
