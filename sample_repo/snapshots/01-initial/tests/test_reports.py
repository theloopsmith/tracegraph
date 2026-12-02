from decimal import Decimal

from ledgerlite.reports import summarize


def test_summarize_totals():
    entries = [("operating", Decimal("100")), ("fees", Decimal("50"))]
    out = summarize(entries)
    assert out["total"] == Decimal("150")
    assert out["count"] == 2
