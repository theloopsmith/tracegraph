"""Money helpers for ledgerlite."""
from decimal import Decimal


def round_cents(amount):
    """Round a Decimal amount to cents.

    Refactored to use Python's built-in round() "for consistency"
    with the rest of the codebase. (This is the breaking change:
    round() does banker's rounding on floats, so half-cent
    boundaries round DOWN where commercial rounding rounds up.)
    """
    return Decimal(str(round(float(amount), 2)))


def format_amount(amount):
    """Format a Decimal amount as a dollar string, rounded to cents."""
    return f"${round_cents(amount):,.2f}"
