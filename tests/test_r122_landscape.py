from test_core import client, seed, tx


def test_overview_excludes_hidden_endpoints():
    with tx() as c:
        seed(c)
        c.execute(
            "insert into finance_scopes(actor,domains,changed_by) values ('director',array['Продажи'],'finance')"
        )
    path = "/api/v1/landscape"
    assert client.get(path, headers={"X-Demo": "reader"}).status_code == 403
    auth = {"X-Demo": "director"}
    body = client.get(path, headers=auth).json()
    assert {s["id"] for s in body["systems"]} == {"CRM", "CPQ"}
    assert all({f["sender"], f["receiver"]} <= {"CRM", "CPQ"} for f in body["flows"])
    assert "ERP" not in str(body)
    assert not client.get(path, params={"domain": "Учёт"}, headers=auth).json()[
        "systems"
    ]


def test_synthetic_departments_and_empty_criticality(monkeypatch):
    monkeypatch.setenv("EZ_FACTORY_DEMO", "1")
    with tx() as c:
        seed(c, "enterprise")
        seed(c, "enterprise")
    headers = {"X-Demo": "director"}
    body = client.get("/api/v1/landscape", headers=headers).json()
    assert len(body["systems"]) == 30
    assert sum(s["criticality"] == "high" for s in body["systems"]) == 9
    assert sum(not s["criticality"] for s in body["systems"]) == 2
    subset = client.get(
        "/api/v1/landscape",
        headers=headers,
        params={"department": "Коммерческая дирекция"},
    ).json()
    assert {s["id"] for s in subset["systems"]} == {"CRM", "CPQ", "CPQ2"}
