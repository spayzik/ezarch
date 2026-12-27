"""Finance acceptance on actual documents and scoped portfolio drill-downs."""
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor

from test_core import client, post, publish
from test_portfolio_registry import proposal
from test_portfolio_safety import expense, setup_catalog
from test_r12_finance import CRM, YEAR, answer, close, exports, get, invoice, license_for, reconciliation
from test_registry_actions import propose


def test_cross_year_refund_reopens_annual_proof_without_second_posting():
    setup_catalog()
    license_for(CRM, "CRM")
    invoice("A", "6500000", "01-01", "12-31", frequency="subscription", attribution="direct").raise_for_status()
    old = close(reconciliation("A", complete=True))
    assert old["confirmed"] == "1400000.00"
    change = {"adjustment": "credit", "correction_of": "A", "posted_on":"2025-02-01"}
    invoice("R", "100000", "01-01", "12-31", **change).raise_for_status()
    report = get("portfolio?period=2024&kind=actual")
    assert report["confirmed"] == 0
    assert report["exact_total"] == "6400000.00"
    assert report["renewals"][0]["needs_review"]
    posted = get("portfolio?period=2025&kind=actual")
    assert posted["exact_total"] is None
    assert [(r["period"],r["reference"],r["signed_net"]) for r in posted["prior_adjustments"]] == [(2024, "R", "-100000.00")]
    assert expense(period=2025,reference="DUP",primary_document="doc-r").status_code == 409
    updated = close({**reconciliation("A","R",complete=True,label="Corrected"),"replaces":old["id"],"replacement_reason":"Получен возврат"})
    assert updated["confirmed"]=="1500000.00"
    assert "подтверждено 1500000.00 ₽" in answer(CRM)["facts"][0][0]
    for rows in exports():
        line=next(row for row in rows if row["source"]=="R")
        assert line["frequency"]=="subscription" and line["attribution"]=="direct"
        assert line["posted_on"]=="2025-02-01" and line["correction_of"]=="A"
        assert line["amount"]=="-100000.00"
        assert sum(Decimal(row["amount"]) for row in rows if row["type"]=="cost")==Decimal("6400000")
        assert next(row for row in rows if row["type"]=="contract")["confirmed"]=="1500000.00"
    scope = client.put("/api/v1/finance/scope",headers={"X-Demo":"security"},json={"actor":"director","domains":["Учёт"]})
    scope.raise_for_status()
    assert get("portfolio?period=2025&kind=actual")["prior_adjustments"]==[]


def test_never_over_refund_across_posting_years():
    setup_catalog()
    license_for(CRM,"CRM")
    invoice("B","120","01-01","02-29").raise_for_status()
    def register(year):
        return invoice(f"C{year}", "90", "01-01","02-29",adjustment="credit",correction_of="B", posted_on=f"{year}-03-01")
    with ThreadPoolExecutor(2) as pool:
        assert sorted(r.status_code for r in pool.map(register,[2024,2025]))==[200,422]
    assert register(2023).status_code==422
    assert get(f"portfolio?kind=actual&period={YEAR}")["exact_total"]=="30.00"


def test_rollups_conserve_every_kopeck_and_respect_archived_provenance():
    setup_catalog()
    # Include part of the existing baseline and split a new bill three ways:
    # part CRM, part CPQ, remainder not yet assigned.
    expense(reference="DETAIL",kind="plan",included=True,amount="5480.20",category="support",frequency="recurring",attribution="direct").raise_for_status()
    expense(reference="HOST",kind="plan",amount="100.01",category="shared",account="CAPEX",shares={"CRM":"33.33","CPQ":"33.33"},frequency="one_time",attribution="indirect").raise_for_status()
    report=get("portfolio?period=2026")
    assert Decimal(report["exact_total"])==Decimal("21000100.01")
    for groups in report["structure"].values():
        assert sum(Decimal(g["exact_amount"]) for g in groups)==Decimal("21000100.01")
        for group in groups:
            assert sum(Decimal(p["exact_amount"]) for p in group["parts"])==Decimal(group["exact_amount"])
    accounts={a["key"]:Decimal(a["exact_amount"]) for a in report["structure"]["account"]}
    assert accounts=={"":Decimal("20994519.80"),"OPEX":Decimal("5480.20"),"CAPEX":Decimal("100.01")}
    # Add a published same-domain duplicate without creating a routing loop.
    change=post("changes?kind=systems&base=1",data={"external_id":"OLD","name":"CRM archive","domain":"Продажи","owner_group":"sales","purpose":"Sales"}).json()["id"]
    assert publish(change)==200
    expense(reference="OLD-BILL",kind="plan",amount="500",shares={"OLD":100},category="support").raise_for_status()
    before = get("portfolio")
    assert publish(propose({"operation":"merge","primary":"CRM","others":["OLD"],"base":2}))==200
    merged=get("portfolio")
    assert before["exact_total"]==merged["exact_total"]
    groups=merged["structure"]["system"]
    assert all(g["key"]!="OLD" for g in groups)
    family=next(g for g in groups if g["key"]=="CRM")
    assert {p["system"] for p in family["parts"]}=={"CRM","OLD"}
    assert Decimal(family["exact_amount"])==Decimal("8000533.34")
    assert Decimal(merged["exact_potential"])==Decimal("1600000")
    proposal(source="P1").raise_for_status()
    proposal(source="P2").raise_for_status()
    disputed=get("portfolio")
    assert all(i["conflict"] for i in disputed["initiatives"])
    assert Decimal(disputed["exact_potential"])==Decimal(0)
    assert Decimal(disputed["exact_confirmed"])==Decimal(0)
