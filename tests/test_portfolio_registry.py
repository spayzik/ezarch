from datetime import date
from decimal import Decimal
import csv, io

from test_core import client, post
from test_portfolio_safety import setup_catalog, contract, expense, proof, report
from apps.api.core import tx, Jsonb
from apps.api.licenses import estimate


def request(path, role="director"):
    response = client.get("/api/v1/" + path, headers={"X-Demo": role})
    response.raise_for_status()
    return response.json()


def proposal(**kwargs):
    body = dict(
        system="CRM",
        period=2026,
        source="licensing",
        owner="sales",
        contract="CRM-24",
        due="2027-01-01",
        evidence="quote",
        amount="1600000",
    )
    return post("initiatives", "finance", {**body, **kwargs})


def decide(key, status):
    return post(
        f"initiatives/{key}/decision",
        "director",
        dict(status=status, evidence="decision"),
    )


def test_no_implicit_permission_or_window():
    setup_catalog()
    original = dict(
        coverage="complete",
        paid_seats=500,
        min_seats=400,
        reserved_seats=0,
        active_unique_90d=310,
        annual_unit_price_rub="16000",
    )
    assert estimate(original) is None
    assert estimate({**original, "can_reduce": True}) is None
    assert estimate({**original, "can_reduce": False})["potential"] == 0
    assert contract(can_reduce=None).json()["estimate"] is None
    assert (
        contract(contract="late", review_by="2026-03-15").json()["estimate"][
            "potential"
        ]
        == 0
    )
    assert (
        contract(contract="notice", review_by="2026-12-30", notice_days=310).json()[
            "estimate"
        ]["potential"]
        == 0
    )
    assert (
        contract(contract="wait", window_start="2026-06-01").json()["estimate"][
            "potential"
        ]
        == 0
    )
    assert (
        contract(contract="unknown-reserve", reserved_seats=None).json()["estimate"]
        is None
    )
    assert report()["potential"] == 1600000


def test_legacy_conditions_preserved_and_reviewed():
    setup_catalog()
    with tx() as c:
        t = c.execute("select terms from licenses").fetchone()["terms"]
        for key in ["permission_source", "permission_explicit"]:
            t.pop(key, None)
        t["can_reduce"] = True
        c.execute("update licenses set terms=%s", (Jsonb(t),))
    legacy = request("licenses")[0]
    assert legacy["terms"]["can_reduce"] is None and legacy["estimate"] is None
    assert legacy["needs_review"] and report()["potential"] is None
    with tx() as c:
        assert c.execute("select terms from licenses").fetchone()["terms"] == t
    data = {
        "contract": "CRM-24",
        "can_reduce": True,
        "source": "terms-42",
        "expected": legacy["version"],
    }
    assert post("licenses/review", "director", data).status_code == 403
    assert post("licenses/review", "finance", data).is_success
    assert post("licenses/review", "finance", data).status_code == 409
    updated = request("licenses")[0]
    assert updated["terms"]["permission_source"] == "terms-42"
    assert updated["estimate"]["potential"] == 1600000
    assert updated["version"] != legacy["version"]
    with tx() as c:
        assert c.execute("select before from license_reviews").fetchone()["before"] == t


def test_scopes_and_export():
    setup_catalog()
    assert contract(
        system="ERP", contract="ERP-7", annual_unit_price_rub="1000"
    ).is_success
    assert report()["potential"] == 1700000
    assert report("minimum=500")["potential"] == 1700000
    assert report("domain=Учёт")["potential"] == 100000
    assert proposal().is_success
    scope = {"actor": "director", "domains": ["Учёт"]}
    assert (
        client.put(
            "/api/v1/finance/scope", headers={"X-Demo": "director"}, json=scope
        ).status_code
        == 403
    )
    assert client.put(
        "/api/v1/finance/scope", headers={"X-Demo": "security"}, json=scope
    ).is_success
    data = report()
    assert data["potential"] == 100000 and data["domains"] == ["Учёт"]
    assert data["total"] == 6000000 and not data["initiatives"]
    assert not data["overlaps"] and not data["plans"]
    assert len(request("licenses")) == 1
    assert report("domain=Продажи")["total"] is None
    assert (
        post(
            "impact/preview?system=CRM&replacement=ERP&revision=1", "director", {}
        ).status_code
        == 404
    )
    assert (
        client.get("/api/v1/portfolio/export", headers={"X-Demo": "reader"}).status_code
        == 403
    )
    file = client.get("/api/v1/portfolio/export", headers={"X-Demo": "director"})
    assert file.is_success and "CRM" not in file.text and "ERP-7" in file.text
    records = list(csv.DictReader(io.StringIO(file.content.decode("utf-8-sig"))))
    assert sum(
        Decimal(r["potential"]) for r in records if r["type"] == "contract"
    ) == Decimal("100000")
    from apps.api.assistant import execute

    with tx() as c:
        assert not execute(c, "director", "license_review", "CRM-24")["facts"]
        assert (
            "6000000" in execute(c, "director", "calculate_tco", "2026")["facts"][0][0]
        )


def test_initiatives_lifecycle_overlap_and_proof():
    setup_catalog()
    a = proposal().json()["id"]
    assert proposal().json()["id"] == a
    b = proposal(source="replacement", amount="1000000").json()["id"]
    data = report()
    assert len(data["initiatives"]) == 2 and all(
        r["conflict"] for r in data["initiatives"]
    )
    assert data["approved"] == data["potential"] == data["confirmed"] == 0
    assert decide(a, "approved").status_code == 409
    assert decide(b, "rejected").is_success
    assert report()["potential"] == 1600000
    assert decide(a, "approved").is_success
    assert report()["approved"] == 1600000 and report()["potential"] == 0
    assert decide(a, "realized").status_code == 422
    assert expense(contract="CRM-24").is_success
    assert proof(transition="100000").is_success
    data = report()
    assert data["confirmed"] == 1500000 and data["potential"] == data["approved"] == 0
    assert next(x for x in data["initiatives"] if x["id"] == a)["status"] == "realized"
    assert proposal(source="double").status_code == 409
    assert data["renewals"][0]["confirmed"] == "1500000.00"


def test_expense_initiative_and_plan_import():
    setup_catalog()
    assert expense(
        kind="plan", reference="host", category="infra", amount="1000"
    ).is_success
    assert (
        proposal(
            contract=None, reference="host", kind="plan", amount="1001"
        ).status_code
        == 422
    )
    x = proposal(contract=None, reference="host", kind="plan", amount="50").json()["id"]
    assert report()["potential"] == 1600050
    assert decide(x, "approved").is_success and report()["approved"] == 50
    assert not report("domain=Учёт")["initiatives"]
    assert post(
        "capabilities", "finance", dict(system="ERP", capability="Budget")
    ).is_success
    assert (
        post("capabilities", "finance", dict(system="ERP", capability="Budget")).json()[
            "created"
        ]
        == 0
    )


def test_independent_multiple_contracts_round_trip():
    from apps.api.assistant import execute

    post("setup", data={"name": "Test", "domain": "D"}).raise_for_status()
    from test_core import publish

    for index, (code, domain) in enumerate([("X", "East"), ("Y", "West")]):
        change = post(
            "changes?kind=systems&base=" + str(index),
            data=dict(
                external_id=code,
                name=code,
                domain=domain,
                purpose="Test",
                owner_group="ops",
            ),
        ).json()
        assert publish(change["id"]) == 200
    basis = dict(
        publisher="S",
        metric="named",
        paid_seats=500,
        min_seats=400,
        reserved_seats=0,
        annual_unit_price_rub="16000",
        coverage="complete",
        as_of="2026-03-16",
        renewal="2027-01-01",
        review_by="2026-10-01",
        active_unique_90d=310,
    )
    rows = [
        dict(basis, contract="X-A", system="X", can_reduce=True),
        dict(basis, contract="Y-A", system="Y", can_reduce=True),
        dict(basis, contract="Y-B", system="Y"),
        dict(basis, contract="Y-C", system="Y", can_reduce=False),
    ]
    batch = {"records": rows, "source": "supply"}
    assert post("licenses/import", "finance", batch).json()["created"] == 4
    assert post("licenses/import", "finance", batch).json()["created"] == 0
    data = report()
    assert (
        data["potential"] == 3200000 and data["assessed"] == 3 and data["total"] is None
    )
    assert report("domain=West")["potential"] == 1600000
    assert report("minimum=499&simulation=X-A")["estimate"]["potential"] == 16000
    assert report("minimum=499&simulation=X-A")["potential"] == 3200000
    csv_result = client.get(
        "/api/v1/portfolio/export?domain=West", headers={"X-Demo": "director"}
    )
    assert csv_result.is_success and "X-A" not in csv_result.text
    records = [
        r
        for r in csv.DictReader(io.StringIO(csv_result.content.decode("utf-8-sig")))
        if r["type"] == "contract"
    ]
    assert {r["contract"]: r["potential"] for r in records} == {
        "Y-A": "1600000",
        "Y-B": "",
        "Y-C": "0",
    }
    with tx() as c:
        fact = execute(c, "director", "license_review", "Y-A")["facts"][0][0]
        assert "1600000" in fact
    assert (
        post(
            "licenses/import",
            "finance",
            {"records": [dict(rows[0], paid_seats=600)], "source": "supply"},
        ).status_code
        == 409
    )


def test_realized_initiative_requires_matching_payment():
    setup_catalog()
    assert expense(
        kind="plan", reference="host", category="infra", amount="1000"
    ).is_success
    assert expense(
        kind="actual", reference="host-a", category="infra", amount="900"
    ).is_success
    key = proposal(contract=None, reference="host", kind="plan", amount="100").json()[
        "id"
    ]
    url = f"initiatives/{key}/realize"
    doc = dict(reference="host-a", document="ACT-H", transition="11.25")
    assert post(url, "finance", doc).status_code == 409
    assert decide(key, "approved").is_success
    assert post(url, "director", doc).status_code == 403
    assert post(url, "finance", doc).json()["net"] == "88.75"
    assert post(url, "finance", doc).status_code == 409
    assert report()["confirmed"] == 88.75 and report()["approved"] == 0
    assert report("domain=Учёт")["confirmed"] is None
    assert expense(reference="lic", contract="CRM-24").is_success
    assert proof(reference="lic", document="ACT-H").status_code == 409


def test_restricted_allocation_does_not_expose_other_domain():
    from apps.api.assistant import execute

    setup_catalog()
    assert expense(
        contract="CRM-24",
        reference="hidden-source",
        vendor="hidden-vendor",
        shares={"ERP": 20, "CRM": 80},
        amount=100000,
    ).is_success
    assert client.put(
        "/api/v1/finance/scope",
        headers={"X-Demo": "security"},
        json={"actor": "director", "domains": ["Учёт"]},
    ).is_success
    for route in ["portfolio?kind=actual", "portfolio/export?kind=actual", "licenses"]:
        r = client.get("/api/v1/" + route, headers={"X-Demo": "director"})
        r.raise_for_status()
        assert all(
            x not in r.text for x in ["CRM-24", "hidden-source", "hidden-vendor"]
        )
    view = report("kind=actual")
    assert view["total"] == 20000 and view["rows"][0]["lines"][0]["share"] is None
    with tx() as c:
        execute(c, "director", "calculate_tco", "ERP", kind="actual", system="ERP")
        saved = c.execute("select evidence from assistant_snapshots").fetchall()
        assert saved and all(
            x not in str(saved) for x in ["CRM-24", "hidden-source", "hidden-vendor"]
        )


def test_different_vendors_must_not_confirm():
    setup_catalog()
    assert expense(
        reference="p", kind="plan", category="infra", vendor="V1", amount=1000
    ).is_success
    assert expense(
        reference="a", kind="actual", category="infra", vendor="V2", amount=900
    ).is_success
    i = proposal(contract=None, reference="p", kind="plan", amount="100").json()["id"]
    assert decide(i, "approved").is_success
    assert (
        post(
            f"initiatives/{i}/realize",
            "finance",
            dict(reference="a", document="ACT-01", transition="0"),
        ).status_code
        == 422
    )
    assert report()["confirmed"] == 0


def test_savings_must_be_positive_and_not_exceed_selected_plan():
    setup_catalog()
    key = proposal(amount="10").json()["id"]
    assert decide(key, "approved").is_success
    assert expense(contract="CRM-24").is_success
    assert proof().status_code == 422
    assert report()["approved"] == 10 and report()["confirmed"] == 0


def test_overrun_is_not_a_realized_saving():
    setup_catalog()
    key = proposal().json()["id"]
    assert decide(key, "approved").is_success
    assert expense(amount=9000000, contract="CRM-24").is_success
    assert proof().status_code == 422
    assert report()["initiatives"][0]["status"] == "approved"
