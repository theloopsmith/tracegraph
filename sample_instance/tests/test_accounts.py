from decimal import Decimal

from ledgerlite.accounts import Account, post_entry


def test_post_entry_rounds_and_adds():
    acct = Account("operating")
    post_entry(acct, Decimal("1.005"))
    # Half-cent boundary: commercial rounding posts 1.01, not 1.00.
    assert acct.balance == Decimal("1.01")
