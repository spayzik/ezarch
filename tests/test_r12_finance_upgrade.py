"""Financial migration lifecycle only on the dedicated pytest fixture database."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import DBAPIError
from test_core import post
from test_portfolio_safety import expense, report, setup_catalog

from apps.api.core import tx


def test_preserve_r11_financial_history_and_refuse_lossy_downgrade():
    setup_catalog()
    for ref, amount in (("R11-A", "2500000"), ("R11-B", "3900000")):
        expense(reference=ref, amount=amount, contract="CRM-24").raise_for_status()
    body = {
        "contract": "CRM-24",
        "period": 2026,
        "document": "Сверка R11",
        "complete": True,
        "transition": "100000",
        "parts": [
            {"reference": ref, "document": "Счёт " + ref} for ref in ("R11-A", "R11-B")
        ],
    }
    preview = post("savings/reconciliations/preview", "finance", body)
    preview.raise_for_status()
    post(
        "savings/reconciliations",
        "finance",
        {
            **body,
            "expected": preview.json()["fingerprint"],
        },
    ).raise_for_status()
    before = report()
    assert before["exact_confirmed"] == "1500000.00"
    conf = Config("alembic.ini")
    try:
        command.downgrade(conf, "035")
        # A previous-version finance proof remains available to the old code.
        with tx() as c:
            assert (
                c.execute(
                    "select evidence->>'document' from invoice_reconciliations"
                ).fetchone()["?column?"]
                == "Сверка R11"
            )
        command.upgrade(conf, "head")
        assert report()["exact_confirmed"] == before["exact_confirmed"]
        expense(
            reference="R12-A",
            amount="100000",
            contract="CRM-24",
            billing_start="2026-01-01",
            billing_end="2026-01-31",
            primary_document="Счёт R12",
        ).raise_for_status()
        with pytest.raises(DBAPIError, match="require restoration"):
            command.downgrade(conf, "035")
        with tx() as c:
            assert (
                c.execute(
                    "select primary_document from expenses where reference='R12-A'"
                ).fetchone()["primary_document"]
                == "Счёт R12"
            )
    finally:
        command.upgrade(conf, "head")
