from test_core import client, post, publish

from apps.api.core import tx, validate


def test_archive_restore_and_replay():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    headers = {"X-Demo": "analyst"}

    def card():
        return client.get("/api/v1/systems/ERP", headers=headers)

    initial = card()
    assert initial.json()["total"] == 3
    assert (
        client.get(
            "/api/v1/systems/ERP", headers={"X-Demo": "sales_reader"}
        ).status_code
        == 404
    )

    def propose(action, etag):
        return client.post(
            "/api/v1/systems/ERP/changes?action=" + action,
            headers={**headers, "If-Match": etag},
        )

    i = propose("archive", initial.headers["etag"]).json()["id"]
    assert "lifecycle" not in card().json()["data"]
    assert publish(i) == 200
    archived = card()
    assert archived.json()["uid"] == initial.json()["uid"]
    assert archived.json()["data"]["lifecycle"] == "archived"
    assert archived.json()["flows"] == initial.json()["flows"]
    assert propose("restore", initial.headers["etag"]).status_code == 412
    with tx() as c:
        assert not validate(c, [["systems", initial.json()["data"]]])
    assert publish(propose("restore", archived.headers["etag"]).json()["id"]) == 200
    assert card().json()["data"]["lifecycle"] == "active"
    assert len(card().json()["history"]) == 3
