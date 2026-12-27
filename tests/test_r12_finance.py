"""Independent R12 controls for interim periods, invoice splits and valid refunds."""

import csv
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

from openpyxl import load_workbook
from test_core import client, post
from test_portfolio_registry import decide, proposal
from test_portfolio_safety import contract, expense, setup_catalog

from apps.api.worker import work

YEAR = 2024
CRM, ERP = "CRM-SYN-24", "ERP-SYN-24"
URL = "savings/reconciliations"


def get(path, role="director"):
    response = client.get("/api/v1/" + path, headers={"X-Demo": role})
    response.raise_for_status()
    return response.json()


def license_for(name, system):
    contract(
        contract=name,
        system=system,
        as_of=f"{YEAR}-03-16",
        review_by=f"{YEAR}-10-01",
        renewal=f"{YEAR + 1}-01-01",
    ).raise_for_status()


def invoice(ref, amount, from_day, to_day, **fields):
    overrides = {"contract": CRM, **fields}
    return expense(
        reference=ref,
        period=YEAR,
        amount=amount,
        primary_document=f"DOC-{ref}",
        billing_start=f"{YEAR}-{from_day}",
        billing_end=f"{YEAR}-{to_day}",
        **overrides,
    )


def reconciliation(*refs, contract=CRM, month=None, complete=False, label="A"):
    return {
        "contract": contract,
        "period": YEAR,
        "document": f"Протокол {label}",
        "transition": "100000.00",
        "complete": complete,
        "through_month": month,
        "parts": [{"reference": key, "document": f"DOC-{key}"} for key in refs],
    }


def ready(body):
    reply = post(URL + "/preview", "finance", body)
    assert reply.is_success, reply.text
    return reply.json(), {**body, "expected": reply.json()["fingerprint"]}


def close(body):
    preview, write = ready(body)
    result = post(URL, "finance", write)
    assert result.is_success, result.text
    assert result.json()["confirmed"] == preview["confirmed"]
    return result.json()


def answer(name):
    job = post(
        "assistant",
        "director",
        {
            "tool": "license_review",
            "query": name,
            "period": YEAR,
        },
    )
    assert job.is_success, job.text
    assert work()
    result = get(f"jobs/{job.json()['id']}")
    assert result["status"] == "done", result
    return result["result"]


def exports():
    endpoint = f"portfolio/export?period={YEAR}&kind=actual"
    headers = {"X-Demo": "director"}
    classic = client.get("/api/v1/" + endpoint, headers=headers)
    sheet = client.get("/api/v1/" + endpoint + "&format=xlsx", headers=headers)
    assert classic.is_success and sheet.is_success
    csv_rows = list(csv.DictReader(classic.content.decode("utf-8-sig").splitlines()))
    book = load_workbook(BytesIO(sheet.content), read_only=True, keep_links=False)
    try:
        cols, *rows = book.active.values
        assert all(
            cell.data_type != "f" for row in book.active.iter_rows() for cell in row
        )
        return csv_rows, [dict(zip(cols, row)) for row in rows]
    finally:
        book.close()


def test_interim_proof_and_annual_replacement_with_no_double_count():
    setup_catalog()
    license_for(CRM, "CRM")
    invoice("JAN-JUN", "3200000", "01-01", "06-30").raise_for_status()
    preview, body = ready(reconciliation("JAN-JUN", month=6))
    assert preview["baseline"] == "4000000.00"
    assert preview["confirmed"] == "700000.00"
    with ThreadPoolExecutor(max_workers=2) as pool:
        replicas = list(pool.map(lambda _: post(URL, "finance", body), range(2)))
    assert all(r.is_success for r in replicas)
    first, mirror = (result.json() for result in replicas)
    assert first["id"] == mirror["id"]
    view = get(f"portfolio?period={YEAR}")
    assert Decimal(view["exact_potential"]) == Decimal(800000)
    assert view["exact_confirmed"] == "700000.00"
    ai = answer(CRM)
    assert "подтверждено 700000.00 ₽" in ai["facts"][0][0]
    assert "закрытые месяцы 01–06 2024 года" in ai["facts"][0][0]
    key = parse_qs(urlsplit(ai["snapshot"]).query)["snapshot"][0]
    evidence = get("assistant/snapshots/" + key)["evidence"]
    assert evidence["lines"][0]["through_month"] == 6

    # A later invoice with a known, disjoint billing period leaves the
    # documented result intact. The annual proof replaces it atomically.
    invoice("JUL-DEC", "3200000", "07-01", "12-31").raise_for_status()
    assert get(f"portfolio?period={YEAR}")["exact_confirmed"] == "700000.00"
    full = close(
        {
            **reconciliation("JAN-JUN", "JUL-DEC", complete=True, label="Annual"),
            "replaces": first["id"],
            "replacement_reason": "Год закрыт",
        }
    )
    prior = get(f"{URL}/{first['id']}", "finance")
    assert prior["cancellation"]["replaced_by"] == full["id"]
    assert full["confirmed"] == "1500000.00"
    assert get(f"portfolio?period={YEAR}")["exact_confirmed"] == "1500000.00"
    for rows in exports():
        row = next(item for item in rows if item["type"] == "contract")
        assert row["confirmed"] == "1500000.00"

    post(
        f"{URL}/{full['id']}/cancel", "finance", {"reason": "Ошибка"}
    ).raise_for_status()
    assert Decimal(get(f"portfolio?period={YEAR}")["exact_confirmed"]) == 0


def test_reject_incomplete_and_cherry_picked_interim_periods():
    setup_catalog()
    license_for(CRM, "CRM")
    invoice("ONLY-JAN", "540000", "01-01", "01-31").raise_for_status()
    assert (
        post(
            URL + "/preview", "finance", reconciliation("ONLY-JAN", month=6)
        ).status_code
        == 422
    )
    invoice("EVEN-MORE-JAN", "12000", "01-01", "01-31").raise_for_status()
    data = reconciliation("ONLY-JAN", month=1)
    assert post(URL + "/preview", "finance", data).status_code == 422
    good, _ = ready(
        reconciliation("ONLY-JAN", "EVEN-MORE-JAN", month=1) | {"transition": "0"}
    )
    assert good["baseline"] == "666666.67"
    assert good["confirmed"] == "114666.67"
    assert (
        post(
            "savings",
            "finance",
            {
                "contract": CRM,
                "reference": "ONLY-JAN",
                "document": "legacy",
                "transition": 0,
            },
        ).status_code
        == 422
    )


def test_shared_invoice_explicit_split_exact_exports_and_scope():
    setup_catalog()
    license_for(CRM, "CRM")
    license_for(ERP, "ERP")
    fields = {
        "contract": None,
        "shares": {"CRM": 50, "ERP": 50},
        "contract_amounts": {CRM: "6400000.00", ERP: "6400000.00"},
    }
    wrong = {**fields, "contract_amounts": {CRM: "6400000.01", ERP: "6399999.99"}}
    assert invoice("SHARED", "12800000", "01-01", "12-31", **wrong).status_code == 422
    invoice("SHARED", "12800000", "01-01", "12-31", **fields).raise_for_status()
    first = close(reconciliation("SHARED", complete=True, label="CRM"))
    second = close(reconciliation("SHARED", contract=ERP, complete=True, label="ERP"))
    assert first["confirmed"] == second["confirmed"] == "1500000.00"
    assert get(f"portfolio?period={YEAR}&kind=actual")["exact_total"] == "12800000.00"
    assert get(f"portfolio?period={YEAR}")["exact_confirmed"] == "3000000.00"
    # Both proofs reference the same physical invoice. No full invoice or
    # other-domain certificate can appear in the auditor's scoped export.
    response = client.put(
        "/api/v1/finance/scope",
        headers={"X-Demo": "security"},
        json={"actor": "director", "domains": ["Учёт"]},
    )
    response.raise_for_status()
    report = get(f"portfolio?period={YEAR}&kind=actual")
    assert report["exact_confirmed"] == "1500000.00"
    assert report["exact_total"] == "6400000.00"
    assert [r["contract"] for r in report["renewals"]] == [ERP]
    for rows in exports():
        assert not any(
            CRM in str(row) or "DOC-SHARED" in str(row) or "Протокол CRM" in str(row)
            for row in rows
        )


def test_refund_reopens_proof_and_caps_total_refunds():
    setup_catalog()
    license_for(CRM, "CRM")
    invoice("ANNUAL", "6500000", "01-01", "12-31").raise_for_status()
    former = close(reconciliation("ANNUAL", complete=True, label="Original"))
    assert former["confirmed"] == "1400000.00"
    cred = {"adjustment": "credit", "correction_of": "ANNUAL"}
    invoice("REFUND", "100000", "01-01", "12-31", **cred).raise_for_status()
    assert (
        invoice("REFUND-OVER", "6400000.01", "01-01", "12-31", **cred).status_code
        == 422
    )
    assert get(f"portfolio?period={YEAR}")["confirmed"] == 0
    assert get(f"portfolio?period={YEAR}&kind=actual")["exact_total"] == "6400000.00"
    altered = close(
        {
            **reconciliation("ANNUAL", "REFUND", complete=True, label="Reopened"),
            "replaces": former["id"],
            "replacement_reason": "Получён возврат по счёту",
        }
    )
    assert altered["confirmed"] == "1500000.00"
    for rows in exports():
        row = next(x for x in rows if x["type"] == "cost" and x["source"] == "REFUND")
        assert row["amount"] == "-100000.00"


def test_initiatives_keep_disjoint_slices_but_block_unqualified_invoice_claims():
    setup_catalog()
    license_for(CRM, "CRM")
    license_for(ERP, "ERP")
    invoice(
        "BASE",
        "12800000",
        "01-01",
        "12-31",
        contract=None,
        shares={"CRM": 50, "ERP": 50},
        contract_amounts={CRM: "6400000.00", ERP: "6400000.00"},
    ).raise_for_status()
    invoice(
        "ADJUST",
        "200000",
        "01-01",
        "12-31",
        contract=None,
        shares={"ERP": 100},
        contract_amounts={ERP: "200000.00"},
        adjustment="debit",
        correction_of="BASE",
    ).raise_for_status()
    a = proposal(
        period=YEAR,
        contract=CRM,
        system="CRM",
        kind="actual",
        reference="BASE",
        source="Обычный счёт",
        amount="100000",
    )
    b = proposal(
        period=YEAR,
        contract=ERP,
        system="ERP",
        kind="actual",
        reference="ADJUST",
        source="Корректировка",
        amount="100000",
    )
    assert a.is_success and b.is_success, (a.text, b.text)
    states = get(f"initiatives?period={YEAR}")
    assert not any(item["conflict"] for item in states)
    expense(
        reference="BASE",
        period=YEAR,
        kind="plan",
        category="infra",
        amount="300000",
    ).raise_for_status()
    general = proposal(
        period=YEAR,
        contract=None,
        system="CRM",
        kind="plan",
        reference="BASE",
        source="Годовая строка без доли договора",
        amount="100000",
    )
    assert general.is_success, general.text
    states = get(f"initiatives?period={YEAR}")
    assert all(item["conflict"] for item in states)
    assert decide(a.json()["id"], "approved").status_code == 409
    assert decide(general.json()["id"], "rejected").is_success
    assert decide(a.json()["id"], "approved").is_success
    assert decide(b.json()["id"], "approved").is_success


def test_legacy_proof_ignores_explicit_slices_of_other_contracts():
    setup_catalog()
    license_for(CRM, "CRM")
    other = "OTHER-CRM-24"
    license_for(other, "CRM")
    expense(
        period=YEAR,
        reference="LEGACY",
        amount="6400000",
        contract=CRM,
    ).raise_for_status()
    post(
        "savings",
        "finance",
        {
            "contract": CRM,
            "reference": "LEGACY",
            "document": "Акт старого договора",
            "transition": "0",
        },
    ).raise_for_status()
    assert get(f"portfolio?period={YEAR}")["exact_confirmed"] == "1600000.00"
    invoice(
        "OTHER",
        "100000.00",
        "01-01",
        "12-31",
        contract=None,
        contract_amounts={other: "100000.00"},
    ).raise_for_status()
    assert get(f"portfolio?period={YEAR}")["exact_confirmed"] == "1600000.00"
    invoice(
        "RELEVANT",
        "100000.00",
        "01-01",
        "12-31",
        contract=None,
        contract_amounts={CRM: "100000.00"},
    ).raise_for_status()
    assert Decimal(get(f"portfolio?period={YEAR}")["exact_confirmed"]) == 0
