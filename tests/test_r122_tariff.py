from decimal import Decimal

import pytest
from fastapi import HTTPException

from apps.api.invoice_reconciliation import elapsed_amount


def test_price_change_and_partial_month_round_once():
    terms = {
        "as_of": "2024-01-01",
        "annual_unit_price_rub": "1800.00",
        "monthly_unit_prices": ["100.00"] * 6 + ["200.00"] * 6,
    }
    assert elapsed_amount(terms, 10, 6) == Decimal("6000.00")
    assert elapsed_amount(terms, 10, 7, 15) == Decimal("6967.74")
    assert elapsed_amount(terms, 10, 12) == Decimal("18000.00")
    assert elapsed_amount(terms, 10, 2, 29) == Decimal("2000.00")
    with pytest.raises(HTTPException):
        elapsed_amount(terms, 10, 2, 30)
    terms.pop("monthly_unit_prices")
    assert elapsed_amount(terms, 10, 6) == Decimal("9000.00")
