from test_identity import login  # noqa: F401
from apps.api.core import tx
from apps.api.feeds import feeds
import json


def test_onboarding_oidc_access_and_provenance(login, monkeypatch):
    analyst = login("a", "analyst")
    sender = login("s", "sender")
    other = login("s2", "sender")
    different = login("r", "receiver")
    security = login("sec", "security")

    def actor(person):
        return person.get("/auth/session").json()["actor"]

    assert (
        analyst.post("/api/v1/setup", json={"name": "Test", "domain": "D"}).status_code
        == 200
    )
    for person in (sender, other, different):
        security.post(
            "/api/v1/people",
            json={"principal": actor(person), "display_name": "QA", "team": "T"},
        ).raise_for_status()
    with tx() as c:
        sid = c.execute(
            "insert into principals(issuer,subject,role) values('https://other.invalid','s','sender') returning id"
        ).fetchone()["id"]
        c.execute(
            "insert into people(principal,display_name,team) values(%s,'Outside','T')",
            (sid,),
        )
    path = "/api/v1/onboarding"
    assert len(analyst.get(path).json()["recipients"]) == 3
    assert (
        analyst.post(
            path + "/requests", json=dict(recipient=str(sid), system_code="SYS")
        ).status_code
        == 422
    )
    alias = actor(sender)
    i = analyst.post(
        path + "/requests", json=dict(recipient=alias, system_code="SYS")
    ).json()["id"]
    answer = path + f"/requests/{i}/answer"
    body = dict(name="QA", owner="A", purpose="X", domain="D")
    for x in (different, other):
        assert not x.get(path).json()["requests"]
        assert x.post(answer, json=body).status_code == 404
    assert sender.post(answer, json=dict(body, source="owner-1")).status_code == 422
    assert sender.post(answer, json=body).is_success
    assert sender.post(answer, json=body).status_code == 409
    row = analyst.get("/api/v1/review").json()["rows"][0]
    assert (
        row["source"].startswith("survey/owner-1-")
        and row["evidence"]["survey"]["external_id"] == "SYS"
    )
    assert "→" not in row["evidence"]["fact"]
    name = row["source"].split("/")[-1]
    assert (
        analyst.post(
            "/api/v1/sources/survey", json=dict(body, source=name, external_id="SYS")
        ).status_code
        == 403
    )
    monkeypatch.setenv(
        "EZ_FEEDS",
        json.dumps(
            [
                dict(
                    kind="survey",
                    name=name,
                    url="https://example.invalid",
                    environment="PROD",
                )
            ]
        ),
    )
    assert feeds() == []
    assert sender.get("/api/v1/review").status_code == 403
    assert "proposal" not in sender.get(path).json()["requests"][0]
    assert "summary" not in sender.get(path).json()
    with tx() as c:
        c.execute("update principals set role='reader' where id=%s", (alias,))
    assert sender.get(path).status_code == 401
    sender = login("s", None)
    assert sender.get(path).status_code == 403
    assert sender.post(answer, json=body).status_code == 403
    with tx() as c:
        c.execute("update principals set enabled=false where id=%s", (alias,))
    assert sender.get(path).status_code == 401
    assert len(analyst.get(path).json()["recipients"]) == 2
