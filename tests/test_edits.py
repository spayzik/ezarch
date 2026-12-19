from test_core import client, post, publish

from apps.api.core import tx


def test_edit_resets_approvals_and_preserves_audit():
    post("setup", data={"domain": "D", "name": "Example"})
    record = {
        "external_id": "A",
        "name": "First",
        "purpose": "P",
        "domain": "D",
        "owner_group": "one",
    }
    path = "changes?kind=systems&base=0"
    i = post(path, data=record).json()["id"]
    assert post(f"changes/{i}/submit").is_success
    assert post(f"changes/{i}/review", "sender").is_success
    change = {"base": 0, "reason": "Уточнение", "edits": {"0": {"name": "Revised"}}}
    url = f"/api/v1/changes/{i}"
    headers = {"X-Demo": "analyst", "If-Match": '"3"'}
    assert client.put(url, headers=headers, json=change).is_success
    assert client.put(url, headers=headers, json=change).status_code == 412
    assert post(f"changes/{i}/review", "receiver").status_code == 403
    data = client.get(url + "/comparison", headers=headers).json()
    assert data["history"][0]["prior_votes"] == ["sender"]
    assert publish(i) == 200
    with tx() as c:
        assert (
            c.execute("select data from systems").fetchone()["data"]["name"]
            == "Revised"
        )


def test_reconcile_conflicts():
    post("setup", data={"domain": "D", "name": "Example"})
    rec = {
        "external_id": "A",
        "name": "First",
        "purpose": "P",
        "domain": "D",
        "owner_group": "one",
    }
    assert publish(post("changes?kind=systems&base=0", data=rec).json()["id"]) == 200
    i, j = [
        post("changes?kind=systems&base=1", data=r).json()["id"]
        for r in (
            {**rec, "name": "Other", "owner_group": "two"},
            {**rec, "name": "New", "purpose": "Changed"},
        )
    ]
    assert publish(i) == 200
    url = f"/api/v1/changes/{j}"
    headers = {"X-Demo": "analyst", "If-Match": '"1"'}
    body = {"base": 2, "reason": "Сверено"}
    assert client.put(url, headers=headers, json=body).status_code == 409
    body["resolutions"] = {"0": {"name": "proposed"}}
    assert client.put(url, headers=headers, json=body).is_success
    assert publish(j) == 200
    with tx() as c:
        assert c.execute("select data from systems").fetchone()["data"] == {
            **rec,
            "name": "New",
            "owner_group": "two",
            "purpose": "Changed",
        }
