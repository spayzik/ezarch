from datetime import UTC, datetime

from test_core import client, post, publish

from apps.api.attestation import reconcile
from apps.api.core import tx


def test_due_reviews():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})

    def schedule(kind, target, role="architect"):
        return client.put(
            "/api/v1/schedules",
            headers={"X-Demo": role},
            json={"kind": kind, "target": target, "owner_group": "bus", "days": 30},
        )

    def review():
        return client.get("/api/v1/schedules", headers={"X-Demo": "analyst"}).json()

    assert schedule("system", "ERP", "reader").status_code == 403
    assert schedule("system", "ERP").is_success
    assert schedule("source", "routes/local").is_success
    first = review()
    assert first["fresh"] == 0 and first["expected"] == 1
    task = next(x for x in first["rows"] if x["kind"] == "system")
    url = f"schedules/{task['id']}/attest"
    i = post(url).json()["id"]
    assert i == post(url).json()["id"]
    assert all(x["overdue"] for x in review()["rows"])
    assert publish(i) == 200
    assert post(url).status_code == 404
    assert post(
        "sources/routes",
        data={
            "source": "local",
            "observed_at": datetime.now(UTC).isoformat(),
            "environment": "PROD",
            "routes": [],
        },
    ).is_success
    assert review()["fresh"] == 1
    with tx() as c:
        c.execute("update attestations set verified_at=now()-interval '31 days'")
        reconcile(c)
        reconcile(c)
        assert (
            c.execute(
                "select count(*) n from review_tasks where closed is null"
            ).fetchone()["n"]
            == 1
        )
    assert review()["rows"][0]["id"] != task["id"]
