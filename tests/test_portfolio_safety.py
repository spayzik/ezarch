from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from test_core import client, post

from apps.api.core import tx
from apps.api.expenses import Expense, split


def setup_catalog():
    post(
        "setup", data={"demo": True, "name": "Север", "domain": "D"}
    ).raise_for_status()


def report(query=""):
    r = client.get("/api/v1/portfolio?" + query, headers={"X-Demo": "director"})
    r.raise_for_status()
    return r.json()


def expense(**kwargs):
    return post(
        "costs",
        "finance",
        dict(
            dict(
                reference="invoice-1",
                period=2026,
                kind="actual",
                vendor="Demo",
                amount="6400000",
                currency="RUB",
                rate=1,
                category="license",
                account="OPEX",
                vat_percent=0,
                shares={"CRM": 100},
            ),
            **kwargs,
        ),
    )


def proof(**kwargs):
    return post(
        "savings",
        "finance",
        dict(
            dict(
                contract="CRM-24",
                reference="invoice-1",
                document="ACT-01",
                transition="0",
            ),
            **kwargs,
        ),
    )


def contract(**kwargs):
    return post(
        "licenses",
        "finance",
        dict(
            dict(
                system="CRM",
                contract="CRM-B",
                publisher="Demo",
                metric="named",
                can_reduce=True,
                paid_seats=500,
                min_seats=400,
                reserved_seats=0,
                active_unique_90d=310,
                annual_unit_price_rub=16000,
                coverage="complete",
                as_of="2026-03-16",
                renewal="2027-01-01",
                review_by="2026-10-01",
            ),
            **kwargs,
        ),
    )


def test_false_savings():
    setup_catalog()
    assert expense(amount=1).is_success
    assert proof().status_code == 422
    assert contract(can_reduce=False).is_success
    assert expense(reference="second", contract="CRM-B").is_success
    assert proof(reference="second").status_code == 422
    assert proof(reference="second", contract="CRM-B").status_code == 422
    assert proof().status_code == 422
    assert report()["confirmed"] == 0
    assert report("minimum=0")["estimate"]["seats"] == 100


def test_scope_and_non_demo_contract():
    setup_catalog()
    assert contract(
        system="ERP",
        contract="ERP-9",
        as_of="2027-01-01",
        review_by="2027-07-01",
        renewal="2027-10-01",
    ).is_success
    scope = report("domain=Учёт&period=2027")
    assert scope["terms"]["contract"] == "ERP-9"
    assert not scope["overlaps"]
    assert not scope["plans"]
    assert scope["potential"] == 1600000
    assert scope["total"] is None
    assert scope["renewals"][0]["owner"] == "erp"


def test_repeated_expense_and_inclusion():
    setup_catalog()
    original = report()["total"]
    assert expense(kind="plan", contract="CRM-24").status_code == 409
    assert expense(kind="plan", included=True, contract="CRM-24").is_success
    assert (
        expense(
            kind="plan", included=True, reference="other", amount="1600000.01"
        ).status_code
        == 422
    )
    assert expense(kind="plan", reference="Invoice-1").status_code == 409
    assert expense(included=True).status_code == 422
    result = report()
    assert result["total"] == original
    assert result["vendors"] == [
        dict(vendor="Demo", amount=6400000, exact_amount="6400000.00", percent=30.48)
    ]
    row = next(x for x in result["rows"] if x["id"] == "CRM")
    assert row["amount"] == 8000000 and row["included"][0]["contract"] == "CRM-24"
    assert sum(Decimal(x["amount"]) for x in row["lines"]) == Decimal(8000000)
    data = {
        "period": 2026,
        "kind": "plan",
        "filename": "x",
        "content": "external_id,plan_rub_2026\nCRM,6399999",
    }
    assert post("costs/import", "finance", data).status_code == 422


def test_allocation_and_precision():
    setup_catalog()
    r = expense(
        currency="USD",
        rate="1.000001",
        rated="2026-01-01",
        rate_source="FX-SYN",
        amount="9876543210987654.32",
        shares={"CRM": "33.33", "ERP": "33.33", "CPQ": "33.34"},
    )
    assert r.is_success
    result = report("kind=actual")
    assert result["exact_total"] == "9876553087530865.31"
    assert result["expenses"][0]["rate_source"] == "FX-SYN"
    assert sum(
        Decimal(x["exact_amount"])
        for x in result["rows"]
        if x["exact_amount"] is not None
    ) == Decimal(result["exact_total"])
    for amount in ("0.01", "0.05", "1.99", "100499.88"):
        e = Expense(
            reference="1",
            period=2026,
            kind="plan",
            vendor="Demo",
            currency="RUB",
            rate=1,
            amount=amount,
            category="service",
            account="OPEX",
            vat_percent=20,
            shares={"A": "33.33", "B": "33.33", "C": "33.34"},
        )
        net, amounts, remainder = split(e)
        assert sum(amounts.values()) == net and not remainder


def test_idempotent_initiative_and_overlap():
    setup_catalog()
    url = "impact/preview?system=CRM&replacement=CPQ&revision=1"
    form = dict(
        horizon=3,
        period=2026,
        parallel="500000",
        migration="1000000",
        retirement="100000",
        extra_annual="50000",
        rationale="Investigate",
        owner="sales",
        document="CASE-1",
        due="2026-12-20",
    )
    plan = post(url, "director", form).json()
    form["expected"] = plan["fingerprint"]

    def save(_):
        return post(url + "&save=true", "director", form).json()["id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(save, range(2)))
    assert ids[0] == ids[1]
    with tx() as c:
        assert c.execute("select count(*) n from scenarios").fetchone()["n"] == 1
    form["parallel"] = "1000000"
    form["expected"] = post(url, "director", form).json()["fingerprint"]
    assert save(0) != ids[0]
    assert all(x["overlap"] for x in report()["plans"])
    assert report()["confirmed"] == 0


def test_evidence_becomes_incomplete_after_additional_invoice():
    setup_catalog()
    assert expense(contract="CRM-24").is_success
    assert proof().is_success
    current = report()
    assert current["confirmed"] == 1600000 and current["potential"] == 0
    assert expense(contract="CRM-24", reference="Balance", amount="5000").is_success
    incomplete = report()
    assert incomplete["confirmed"] == 0 and incomplete["potential"] is None
    assert incomplete["renewals"][0]["needs_review"]
    assert proof().status_code == 422


def test_legacy_proof_becomes_ambiguous():
    from apps.api.assistant import execute

    setup_catalog()
    assert expense().is_success and proof().is_success
    assert report()["confirmed"] == 1600000
    assert contract().is_success
    data = report()
    assert data["confirmed"] == 0
    assert next(x for x in data["renewals"] if x["contract"] == "CRM-24")[
        "needs_review"
    ]
    with tx() as c:
        facts = execute(c, "director", "license_review", "CRM-24")["facts"]
        assert "подтверждено 0 ₽" in facts[0][0]
        assert c.execute("select net from saving_proofs").fetchone()["net"] == 1600000


def test_unknown_owners_are_explicit():
    setup_catalog()
    with tx() as c:
        c.execute("update systems set data=data-'owner_group' where id='CRM'")
        c.execute(
            """update systems set data=data||'{"owner_group":"   "}'::jsonb where id='CPQ'"""
        )
    scenario = post(
        "impact/preview?system=CRM&replacement=CPQ&revision=1", "director", {}
    ).json()
    assert set(scenario["owners"].values()) == {"Владелец не назначен"}
    assert "Назначить владельца для CRM" in scenario["unresolved"]
    assert report()["renewals"][0]["owner"] is None


def test_reconcile_partial_invoices_and_cancel():
    setup_catalog()
    for ref, amount in (("INV-A", "2500000"), ("INV-B", "3900000")):
        assert expense(reference=ref, amount=amount, contract="CRM-24").is_success
    assert proof(reference="INV-A").status_code == 422
    body = {
        "contract": "CRM-24",
        "period": 2026,
        "document": "Сверка годового остатка",
        "transition": "100000",
        "complete": False,
        "parts": [{"reference": "INV-A", "document": "Акт A"}],
    }
    preview = post("savings/reconciliations/preview", "finance", body)
    assert preview.is_success, preview.text
    assert preview.json()["paid"] == "2500000.00"
    assert preview.json()["remaining"] == ["INV-B"]
    assert preview.json()["confirmed"] == "0.00"
    body["parts"].append({"reference": "INV-B", "document": "Акт B"})
    body["complete"] = True
    result = post("savings/reconciliations/preview", "finance", body).json()
    body["expected"] = result["fingerprint"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        writes = list(
            pool.map(
                lambda _: post("savings/reconciliations", "finance", body), range(2)
            )
        )
    assert all(r.is_success for r in writes)
    assert writes[0].json()["id"] == writes[1].json()["id"]
    assert report()["exact_confirmed"] == "1500000.00"
    result = post(
        f"savings/reconciliations/{writes[0].json()['id']}/cancel",
        "finance",
        {"reason": "Ошибка документа"},
    )
    assert result.is_success
    assert Decimal(report()["exact_confirmed"]) == 0
