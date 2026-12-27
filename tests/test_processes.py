from datetime import UTC, datetime

from test_core import client, post


def read(path="processes", role="architect"):
    return client.get("/api/v1/" + path, headers={"X-Demo": role})


def setup(enterprise=False):
    result = post(
        "setup",
        data={
            "demo": True,
            "dataset": "enterprise" if enterprise else "north",
            "name": "Тест",
            "domain": "D",
        },
    )
    assert result.is_success, result.text
    if not enterprise:
        result = post(
            "processes",
            "architect",
            {
                "name": "Заказ",
                "domain": "Продажи",
                "department": "Сбыт",
                "owner": "Руководитель",
                "criticality": "Высокая",
                "status": "Действует",
                "systems": ["CRM", "CPQ", "ESB", "ERP", "MDM"],
                "flows": ["F-A2", "F-A3"],
                "documentation": "SLA-02",
                "rto": 60,
            },
        )
        assert result.is_success, result.text


def test_process_access_and_links():
    setup(enterprise=True)
    item = read("processes/1").json()
    assert {"CRM", "CPQ", "ESB", "ERP", "MDM"} == set(item["systems"])
    assert item["links"] and item["routes"] and item["fields"]
    for role in ("reader", "auditor", "sales_reader", "finance", "security"):
        for path in ("processes", "processes/1?revision=1", "processes/services"):
            assert read(path, role).status_code == 403
    for role in ("director", "ops"):
        assert "fields" not in read("processes/1", role).json()
    for query in ("system=ESB", "flow=F-A4", "q=коммерческого"):
        assert (
            read("processes?" + query, "analyst").json()["items"][0]["id"] == item["id"]
        )
    assert read("processes?flow=F-D1").json()["items"] == []
    assert "provider" not in read("processes/1", "analyst").json()["links"][0]
    client.put(
        "/api/v1/finance/scope",
        headers={"X-Demo": "security"},
        json={"actor": "director", "domains": ["Продажи"]},
    ).raise_for_status()
    assert read("processes/1", "director").status_code == 403
    assert read("processes", "director").status_code == 403


def test_process_history_and_invalid_references():
    setup()
    item = read().json()["items"][0]
    del item["id"], item["revision"]
    assert post("processes", "architect", item).status_code == 409
    draft = {**item, "name": "Продажа", "dependencies": [1], "rpo": 0}
    assert post("processes", "ops", draft).status_code == 403
    for override in (
        {"systems": ["ERP"]},
        {"flows": ["missing"]},
        {"dependencies": [999]},
        {"services": [987]},
        {"rto": -1},
    ):
        assert post("processes", "architect", {**draft, **override}).status_code == 422
    created = post("processes", "architect", draft).json()
    path = "processes/" + str(created["id"])
    assert read(path).json()["related"][0]["upstream"]
    assert read("processes/1").json()["related"][0]["downstream"]
    original = read("processes/1?revision=1").json()
    assert original["related"] == []
    assert original["routes"] and original["fields"]

    def edit():
        return client.put(
            "/api/v1/" + path,
            headers={"X-Demo": "architect", "If-Match": '"1"'},
            json={**draft, "rpo": 20},
        )

    assert edit().json()["revision"] == 2
    assert edit().status_code == 412
    assert read(path + "?revision=1").json()["rpo"] == 0
    assert read(path).json()["rpo"] == 20


def test_incident_evidence_is_explicit_and_versioned():
    setup()
    for env in ["PROD", "TEST"]:
        post(
            "health/instances",
            "ops",
            {
                "id": "esb-01",
                "environment": env,
                "system": "ESB",
                "metric_label": "esb-01",
                "ttl": 120,
            },
        ).raise_for_status()
    event = post(
        "health/events",
        "ops",
        {
            "instance": "esb-01",
            "environment": "PROD",
            "occurred": datetime.now(UTC).isoformat(),
            "fact": "Отказ ESB",
            "classification": "Факт",
            "source": "Тестовый монитор",
            "up": 0,
            "flows": ["F-A2", "F-A3"],
        },
    ).json()["id"]
    path = "operations/impact?instance=esb-01&environment="
    assert read(path + "TEST", "ops").json()["processes"] == []
    url = path + "PROD&incident_id=" + str(event)
    entry = read(url, "ops").json()["processes"][0]
    assert entry["proof"] is None
    assert {route["id"] for route in entry["routes"]} == {"F-A2", "F-A3"}
    assert entry["rto"] == 60
    proof = {
        "revision": 1,
        "incident_id": event,
        "proof": "Провалена проверка процесса",
    }
    endpoint = "processes/1/disruptions"
    assert post(endpoint, "architect", proof).status_code == 403
    assert post(endpoint, "ops", {**proof, "revision": 2}).status_code == 409
    assert post(endpoint, "ops", proof).is_success
    assert post(endpoint, "ops", proof).status_code == 409
    assert read(url, "ops").json()["processes"][0]["proof"] == proof["proof"]
    assert read(path + "PROD", "ops").json()["processes"][0]["proof"] is None
