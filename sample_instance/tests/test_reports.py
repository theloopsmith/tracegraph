from decimal import Decimal

from ledgerlite.reports import summarize


def test_summarize_totals():
    entries = [("operating", Decimal("100")), ("fees", Decimal("50"))]
    out = summarize(entries)
    assert out["total"] == Decimal("150")
    assert out["count"] == 2


def test_summarize_with_pending():
    entries = [("operating", Decimal("100"))]
    pending = [("operating", Decimal("25"))]
    out = summarize(entries, include_pending=True, pending=pending)
    assert out["total"] == Decimal("125")
    assert out["count"] == 2
