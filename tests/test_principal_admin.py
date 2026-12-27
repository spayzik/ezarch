from uuid import uuid4

from test_identity import login as login  # noqa: PLC0414

from apps.api.core import tx


def test_principal_change_is_issuer_scoped_and_expires_sessions(login):
    author = login("employee", "analyst")
    old_id = author.get("/auth/session").json()["actor"]
    author.post(
        "/api/v1/setup", json={"name": "Проверка", "domain": "Лаборатория"}
    ).raise_for_status()
    job = (
        author.post("/api/v1/imports", json={"files": {}})
        .raise_for_status()
        .json()["id"]
    )
    supervisor = login("administrator", "security")
    foreign = uuid4()
    with tx() as c:
        c.execute(
            "insert into principals(id,issuer,subject,role) values(%s,'https://other.invalid','synthetic','director')",
            (foreign,),
        )
    endpoint = "/api/v1/access/principals"
    assert author.get(endpoint).status_code == 403
    rows = supervisor.get(endpoint).raise_for_status().json()["rows"]
    assert {row["id"] for row in rows} == {old_id}
    assert "subject" not in rows[0]
    decision = {
        "expected": rows[0]["version"],
        "action": "reader",
        "reason": "Смена обязанностей",
    }
    url = endpoint + "/" + old_id
    assert (
        supervisor.put(endpoint + "/" + str(foreign), json=decision).status_code == 404
    )
    assert (
        supervisor.put(url, json={**decision, "action": "security"}).status_code == 422
    )
    assert (
        supervisor.put(url, json=decision).raise_for_status().json()["role"] == "reader"
    )
    assert supervisor.put(url, json=decision).status_code == 412
    assert author.get("/auth/session").status_code == 401
    assert login("employee", None).get("/api/v1/jobs/" + str(job)).status_code == 403
    rows = supervisor.get(endpoint).json()["rows"]
    assert supervisor.put(
        url, json={**decision, "expected": rows[0]["version"], "action": "disable"}
    ).is_success
    login("employee", None, True)


def test_publication_rechecks_architect_after_authentication(login):
    import pytest
    from fastapi import HTTPException

    from apps.api.core import advance
    from apps.api.identity import Principal

    analyst = login("architectural-author", "analyst")
    analyst.post(
        "/api/v1/setup", json={"name": "Проверка", "domain": "Лаборатория"}
    ).raise_for_status()
    item = {
        "external_id": "NEW",
        "name": "Карточка",
        "domain": "Лаборатория",
        "purpose": "Проверка доступа",
        "owner_group": "team",
    }
    change = (
        analyst.post("/api/v1/changes?kind=systems&base=0", json=item)
        .raise_for_status()
        .json()["id"]
    )
    path = f"/api/v1/changes/{change}/"
    analyst.post(path + "submit").raise_for_status()
    login("sender-approval", "sender").post(path + "review").raise_for_status()
    login("receiver-approval", "receiver").post(path + "review").raise_for_status()
    architect = login("architecture-role", "architect")
    former_id = architect.get("/auth/session").json()["actor"]
    prior_authorization = Principal("architect", former_id)
    security = login("architecture-administrator", "security")
    list_path = "/api/v1/access/principals"
    row = next(
        r for r in security.get(list_path).json()["rows"] if r["id"] == former_id
    )
    security.put(
        list_path + "/" + former_id,
        json={
            "action": "disable",
            "expected": row["version"],
            "reason": "Проверка отзыва",
        },
    ).raise_for_status()
    # The earlier authenticated request resumes at the transaction boundary.
    with pytest.raises(HTTPException) as error, tx() as c:
        advance(c, prior_authorization, change, "publish")
    assert error.value.status_code == 403
    with tx() as c:
        assert c.execute("select rev from org").fetchone()["rev"] == 0
