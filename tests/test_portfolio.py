import json
from pathlib import Path

from test_core import client, post

from apps.api.core import tx
from apps.api.portfolio import estimate, seed


def test_money():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    with tx() as c:
        seed(c)
        seed(c)
    assert client.get("/api/v1/costs", headers={"X-Demo": "analyst"}).status_code == 403
    data = client.get("/api/v1/portfolio", headers={"X-Demo": "director"}).json()
    expected = json.loads(Path("fixtures/checks.json").read_text())["portfolio"]
    assert float(data["total"]) == expected["total_plan_rub"]
    assert float(data["estimate"]["potential"]) == expected["potential_rub"]
    assert estimate(data["terms"], 500)["potential"] == 0
    assert estimate({**data["terms"], "coverage": "partial"}) is None
    assert (
        post(
            "impact/preview?system=CRM&replacement=CPQ&revision=1&save=true", "director"
        ).json()["affected"][0]["local_code"]
        == "B1"
    )
    with tx() as c:
        assert (
            c.execute("select sender from flows where id='F-B1'").fetchone()["sender"]
            == "CRM"
        )


def test_allocation():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    record = {
        "reference": "hosting-2026",
        "period": 2026,
        "kind": "actual",
        "vendor": "Демо",
        "amount": "120.00",
        "currency": "USD",
        "rate": "90.00",
        "category": "infra",
        "account": "OPEX",
        "vat_percent": 20,
        "shares": {"CRM": 60, "ERP": 30},
    }
    assert post("costs", "director", record).status_code == 403
    assert post("costs", "finance", record).status_code == 422
    record["rated"] = "2026-03-01"
    assert (
        post(
            "costs", "finance", {**record, "shares": {"CRM": 70, "ERP": 31}}
        ).status_code
        == 422
    )
    result = post("costs", "finance", record)
    assert result.status_code == 200, result.text
    assert float(result.json()["remaining"]) == 900
    assert post("costs", "finance", record).status_code == 409

    def report(query):
        return client.get(
            "/api/v1/costs?" + query, headers={"X-Demo": "director"}
        ).json()

    assert float(report("kind=actual")["total"]) == 9000
    assert float(report("kind=actual&domain=Продажи")["total"]) == 5400
    assert report("kind=actual&period=2027")["total"] is None
    assert float(report("kind=plan")["total"]) == 21000000
    assert (
        post(
            "costs", "finance", {**record, "kind": "plan", "reference": "CRM-24"}
        ).status_code
        == 409
    )
