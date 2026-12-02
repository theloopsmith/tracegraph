from decimal import Decimal

from ledgerlite.money import format_amount, round_cents


def test_round_cents_half_up():
    # Half-cent boundaries round UP (commercial rounding).
    assert round_cents(Decimal("0.125")) == Decimal("0.13")
    assert round_cents(Decimal("2.675")) == Decimal("2.68")


def test_format_amount():
    assert format_amount(Decimal("1234.5")) == "$1,234.50"
