from decimal import Decimal

from ledgerlite.fees import compute_fee


def test_fee_small():
    assert compute_fee(Decimal("200")) == Decimal("3.00")


def test_fee_half_cent_rounds_up():
    # 1.5% of 575 is exactly 8.625 — a half-cent boundary.
    assert compute_fee(Decimal("575")) == Decimal("8.63")
