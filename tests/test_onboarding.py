from test_core import post, client, publish


def inbox(role="analyst"):
    return client.get("/api/v1/onboarding", headers={"X-Demo": role})


def test_invitation_scope_and_answer():
    url = "onboarding/requests"
    data = dict(system_code="WMS", recipient="sender")
    assert post(url, data=data).status_code == 409
    post("setup", data={"name": "Control", "domain": "D"})
    for role in ["reader", "architect", "auditor", "sales_reader", "finance"]:
        assert inbox(role).status_code == 403
        assert post(url, role, data).status_code == 403
    assert post(url, data={**data, "recipient": "reader"}).status_code == 422
    i = post(url, data=data).json()["id"]
    assert post(url, data=data).status_code == 409
    assert not inbox("receiver").json()["requests"]
    assert "summary" not in inbox("sender").json()
    answer = f"{url}/{i}/answer"
    body = dict(
        name="Склад",
        domain="Снабжение",
        owner="supply",
        purpose="Учёт остатков",
        peer="ERP",
    )
    assert post(answer, "receiver", body).status_code == 404
    assert post(answer, "analyst", body).status_code == 403
    assert post(answer, "sender", body).is_success
    assert post(answer, "sender", body).status_code == 409
    assert post(f"{url}/{i}/cancel").status_code == 409
    assert "proposal" not in inbox("sender").json()["requests"][0]
    state = inbox().json()
    assert state["summary"]["systems"] == 0 and state["summary"]["awaiting"] == 1
    proposal = state["requests"][0]["proposal"]
    project = post(f"review/{proposal}?action=draft").json()
    assert inbox().json()["summary"]["drafts"] == 1
    assert publish(project) == 200
    assert inbox().json()["summary"]["systems"] == 1
    assert inbox().json()["summary"]["flows"] == 0
    j = post(url, data=data).json()["id"]
    assert post(f"{url}/{j}/cancel").is_success
    assert post(f"{url}/{j}/answer", "sender", body).status_code == 409


def test_unknown_owners_and_fields_link_to_scoped_gaps():
    from apps.api.core import tx

    post("setup", data={"name": "Test", "domain": "D", "demo": True})
    with tx() as c:
        c.execute("update systems set data=data-'owner_group' where id='ERP'")
    summary = inbox().json()["summary"]
    for path, key in [
        ("systems?missing=owner", "unowned"),
        ("flows?missing=fields", "unknown_contracts"),
    ]:
        url = "/api/v1/catalog/" + path
        response = client.get(url, headers={"X-Demo": "analyst"}).json()
        assert response["total"] == summary[key] > 0
        assert client.get(url, headers={"X-Demo": "sales_reader"}).status_code == 403
