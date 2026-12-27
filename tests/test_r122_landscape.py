from test_core import client, seed, tx


def test_overview_excludes_hidden_endpoints():
    with tx() as c:
        seed(c)
        c.execute("insert into finance_scopes(actor,domains,changed_by) values ('director',array['Продажи'],'finance')")
    path = "/api/v1/landscape"
    assert client.get(path, headers={"X-Demo": "reader"}).status_code == 403
    auth = {"X-Demo": "director"}
    body = client.get(path, headers=auth).json()
    assert {s["id"] for s in body["systems"]} == {"CRM", "CPQ"}
    assert all({f["sender"], f["receiver"]} <= {"CRM", "CPQ"} for f in body["flows"])
    assert "ERP" not in str(body)
    assert not client.get(path, params={"domain": "Учёт"}, headers=auth).json()["systems"]
