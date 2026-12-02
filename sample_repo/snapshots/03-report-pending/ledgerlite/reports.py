"""Summary reports for ledgerlite."""
from decimal import Decimal

from .fees import compute_fee


def summarize(entries, include_pending=False, pending=None):
    """Summarize (account_name, Decimal amount) entries.

    With include_pending=True, pending entries are counted too.
    """
    rows = list(entries)
    if include_pending and pending:
        rows.extend(pending)
    total = sum((amt for _, amt in rows), Decimal("0"))
    return {"total": total, "fees": compute_fee(total), "count": len(rows)}
