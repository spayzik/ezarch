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


def test_license_metrics_and_proof():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    t = {
        "system": "ERP",
        "contract": "ERP-C",
        "metric": "concurrent",
        "can_reduce": True,
        "publisher": "Demo",
        "paid_seats": 60,
        "peak": 44,
        "min_seats": 40,
        "reserved_seats": 4,
        "annual_unit_price_rub": "50.00",
        "as_of": "2026-02-01",
        "renewal": "2027-01-15",
        "review_by": "2026-12-19",
        "coverage": "complete",
    }
    assert post("licenses", "analyst", t).status_code == 403
    assert post("licenses", "finance", t).json()["estimate"]["seats"] == 12
    assert estimate({**t, "metric": "server"}) is None
    assert (
        estimate(
            {**t, "metric": "server", "metric_unit": "cores", "deployed_units": 53}
        )["seats"]
        == 3
    )
    proof = {
        "contract": "ERP-C",
        "document": "Doc-1",
        "reference": "Actual-1",
        "transition": "50.00",
    }
    assert post("savings", "finance", proof).status_code == 422
    actual = {
        "reference": "Actual-1",
        "period": 2026,
        "kind": "actual",
        "vendor": "Demo",
        "amount": "2500",
        "currency": "RUB",
        "rate": 1,
        "category": "license",
        "account": "OPEX",
        "vat_percent": 0,
        "shares": {"ERP": 100},
    }
    assert post("costs", "finance", actual).is_success
    assert post("savings", "director", proof).status_code == 403
    assert float(post("savings", "finance", proof).json()["net"]) == 450
    assert post("savings", "finance", proof).status_code == 409
    assert (
        client.get("/api/v1/licenses", headers={"X-Demo": "analyst"}).status_code == 403
    )
    assert (
        float(
            client.get("/api/v1/portfolio", headers={"X-Demo": "director"}).json()[
                "confirmed"
            ]
        )
        == 450
    )


def test_scenario_costs_and_snapshot():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    url = "impact/preview?system=CRM&replacement=CPQ&revision=1"
    form = {
        "period": 2026,
        "migration": "1500000",
        "retirement": "500000",
        "extra_annual": "250000",
        "decision": "study",
        "rationale": "Проверить B1",
    }
    plan = post(url, "director", form).json()
    assert float(plan["before"]) == 12000000 and float(plan["after"]) == 6250000
    assert float(plan["delta"]) == 5750000
    assert (
        plan["economics"]["months"] == 4
        and float(plan["economics"]["annual"]) == 7750000
    )
    partial = post(
        url,
        "director",
        {**form, "retained": "7750000", "parallel": "500000", "due": "2027-01-01"},
    ).json()
    assert (
        partial["economics"]["months"] is None and float(partial["delta"]) == -2500000
    )
    assert plan["affected"][0]["internal"] is True
    assert plan["affected"][0]["fields"] == 0
    assert post(
        url + "&save=true", "director", {**form, "expected": plan["fingerprint"]}
    ).is_success
    assert (
        post(
            url + "&save=true",
            "director",
            {**form, "migration": "0", "expected": plan["fingerprint"]},
        ).status_code
        == 409
    )
    with tx() as c:
        assert c.execute("select count(*) n from scenarios").fetchone()["n"] == 1
        assert (
            c.execute("select sender from flows where id='F-B1'").fetchone()["sender"]
            == "CRM"
        )
    assert post(url, "director", {"period": 2027}).json()["delta"] is None


def test_renewal_right_and_growth():
    t = dict(
        coverage="complete",
        can_reduce=True,
        metric="named",
        as_of="2026-03-16",
        renewal="2027-01-01",
        review_by="2026-11-15",
        paid_seats=500,
        min_seats=400,
        reserved_seats=0,
        active_unique_90d=310,
        annual_unit_price_rub="16000",
    )
    assert estimate(t)["potential"] == 1600000 and estimate(t)["confirmed"] == 0
    assert estimate(dict(t, can_reduce=False))["potential"] == 0
    assert estimate(dict(t, active_unique_90d=480))["potential"] == 320000
    assert estimate(dict(t, active_unique_90d=510))["potential"] == 0
    assert estimate(dict(t, coverage="partial")) is None
