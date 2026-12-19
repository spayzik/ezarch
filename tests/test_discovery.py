import json
from pathlib import Path

from test_core import client, post


def test_observation(reset):
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    d = json.loads(Path("fixtures/routes.json").read_text())
    assert post("sources/routes", data=d).json() == 3
    assert post("sources/routes", data=d).json() == 0
    rows = client.get("/api/v1/review", headers={"X-Demo": "analyst"}).json()["rows"]
    assert rows[0]["evidence"]["new"]["name"] == "validUntil"
    assert post(
        f"review/{rows[0]['id']}?action=draft&master=ERP&version=2.2"
    ).is_success
    assert len(client.get("/api/v1/fields", headers={"X-Demo": "analyst"}).json()) == 10
    assert (
        post(
            "sources/openapi", data={"paths": {}, "$ref": "https://invalid.example"}
        ).status_code
        == 422
    )


def test_without_catalog():
    post("setup", data={"name": "Test", "domain": "D"})
    source = json.loads(Path("fixtures/routes.json").read_text())
    assert post("sources/routes", data=source).json() == 3
    rows = client.get("/api/v1/review", headers={"X-Demo": "analyst"}).json()["rows"]
    assert rows[0]["evidence"]["kind"] == "Новая связь"
    survey = {
        "name": "First",
        "owner": "bus",
        "purpose": "Demo",
        "domain": "D",
        "peer": "Unknown",
        "source": "owner",
        "external_id": "first",
    }
    assert post("sources/survey", data=survey).json() == 1
    row = client.get("/api/v1/review", headers={"X-Demo": "analyst"}).json()["rows"][-1]
    result = post(f"review/{row['id']}?action=draft")
    assert result.status_code == 200 and result.json() == 1
    assert client.get("/api/v1/systems", headers={"X-Demo": "analyst"}).json() == []


def test_openapi_yaml():
    raw = "openapi: 3.1.0\npaths:\n  /prices:\n    get: {}"
    assert post("sources/openapi", data={"yaml": raw}).json() == 1
    assert (
        post(
            "sources/openapi",
            data={"yaml": raw + "\nexternal:\n  $ref: https://invalid.example"},
        ).status_code
        == 422
    )
    assert post("sources/openapi", data={"yaml": "paths: &a [*a]"}).status_code == 422


def test_alias_publication():
    from test_core import publish

    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    source = json.loads(Path("fixtures/routes.json").read_text())
    assert post("sources/routes", data=source).json() == 3

    def read(path, role="analyst"):
        return client.get("/api/v1/" + path, headers={"X-Demo": role}).json()

    rows = read("review")["rows"]
    for row, target, alias in [
        (rows[2], "CRM", "CRM-Sales"),
        (rows[1], "WMS", "Логистика"),
    ]:
        result = post(f"review/{row['id']}?action=draft&target={target}")
        assert result.is_success, result.text
        assert not read("systems/" + target)["aliases"]
        assert publish(result.json()) == 200
        assert read("systems/" + target)["aliases"] == [
            {"alias": alias, "environment": "PROD"}
        ]
    assert len(read("systems")) == 6
    assert len(read("flows")) == 7
    assert read("search?q=CRM-Sales")[0]["data"]["external_id"] == "CRM"
    assert not read("search?q=Логистика", "sales_reader")
    assert post("sources/routes", data=source).json() == 0
    assert len(read("review")["aliases"]) == 2
    source["environment"] = "TEST"
    assert post("sources/routes", data=source).json() == 3
    assert all(
        "confirmed_receiver" not in p["evidence"]
        for p in read("review")["rows"]
        if p["environment"] == "TEST"
    )
