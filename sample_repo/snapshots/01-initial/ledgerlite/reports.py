"""Summary reports for ledgerlite."""
from decimal import Decimal

from .fees import compute_fee


def summarize(entries):
    """Summarize a list of (account_name, Decimal amount) entries."""
    total = sum((amt for _, amt in entries), Decimal("0"))
    return {"total": total, "fees": compute_fee(total), "count": len(entries)}
