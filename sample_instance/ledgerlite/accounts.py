"""Accounts and journal entries for ledgerlite."""
from decimal import Decimal

from .money import round_cents


class Account:
    def __init__(self, name):
        self.name = name
        self.balance = Decimal("0")


def post_entry(account, amount):
    """Post an amount to an account, rounded to cents."""
    account.balance += round_cents(amount)
    return account.balance
