"""The receiver gets exactly the amount that the caller wrote."""

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from ergo_agent.core.builder import TransactionBuilder

ADDRESS = "9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By"


def builder():
    wallet = MagicMock()
    wallet.address = ADDRESS
    return TransactionBuilder(MagicMock(), wallet)


@pytest.mark.parametrize("amount", [2.01, 2.03, 4.1, 8.2, 0.001, 1.5, 99999.99])
def test_send_funds_does_not_lose_a_nanoerg(amount):
    tx = builder().send_funds(ADDRESS, amount)
    assert tx._outputs[0]["amount_nanoerg"] == int(Decimal(str(amount)) * 10**9)


def test_every_amount_with_three_decimals_is_exact():
    wrong = [
        n for n in range(1, 10_000)
        if builder().send_funds(ADDRESS, n / 1000)._outputs[0]["amount_nanoerg"] != n * 10**6
    ]
    assert wrong == []


def test_fee_is_exact():
    assert builder().with_fee(2.01)._fee_nanoerg == 2_010_000_000


@pytest.mark.parametrize("amount", [float("nan"), float("inf")])
def test_amounts_that_are_no_number_are_refused(amount):
    with pytest.raises((ValueError, OverflowError)):
        builder().send_funds(ADDRESS, amount)
