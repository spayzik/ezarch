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
