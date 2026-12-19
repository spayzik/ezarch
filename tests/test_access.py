from test_core import client, post

from apps.api.assistant import execute
from apps.api.core import tx
from apps.api.worker import claim, finish, work


def read(path, role="auditor"):
    return client.get("/api/v1/" + path, headers={"X-Demo": role})


def policy(domains, hidden, version=1, role="security"):
    return client.put(
        "/api/v1/access",
        headers={"X-Demo": role, "If-Match": f'"{version}"'},
        json={"domains": domains, "hidden": hidden},
    )


def test_scope_and_revocation():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    assert not read("state").json()["systems"]
    assert policy(["Продажи"], [], role="analyst").status_code == 403
    assert policy(["Продажи"], []).is_success
    assert policy([], []).status_code == 412
    assert read("systems/ERP").status_code == 404
    assert not read("graph/path?interaction=INT-142").json()["steps"]
    assert not read("contracts?flow=F-A4").json()
    domains = read("access", "security").json()["available"]
    assert policy(domains, [], 2).is_success
    assert len(read("fields").json()) == 10
    assert post(
        "comments", data={"kind": "fields", "target": "FLD-31", "text": "private-note"}
    ).is_success
    q = {"tool": "trace_field", "query": "Price"}
    job = post("assistant", "auditor", q).json()["id"]
    assert work()
    assert "purchasePrice" in read(f"jobs/{job}").text
    late = post("assistant", "auditor", q).json()["id"]
    pending = claim()
    assert policy(domains, ["FLD-41"], 3).is_success
    finish(pending, "done", {"facts": ["purchasePrice"]})
    for path in [
        "state",
        "fields",
        "mapping",
        "search?q=purchasePrice",
        "contracts?flow=F-A4",
        "contracts?flow=F-A3",
        "lineage?fieldId=FLD-31",
        "lineage?fieldId=FLD-41",
        f"jobs/{job}",
        f"jobs/{late}",
    ]:
        r = read(path)
        assert r.is_success, r.text
        assert all(
            term not in r.text for term in ["FLD-41", "purchasePrice", "private-note"]
        ), path
    assert len(read("fields").json()) == 9
    assert len(read("mapping").json()) == 4
    for endpoint in [
        "audit",
        "revisions",
        "review",
        "access",
        "access/fields",
        "portfolio",
    ]:
        assert read(endpoint).status_code == 403
    assert (
        post(
            "comments",
            "auditor",
            {"kind": "fields", "target": "FLD-31", "text": "test"},
        ).status_code
        == 403
    )
    with tx() as c:
        assert not execute(c, "auditor", "trace_field", "Price")["facts"]
        assert not execute(c, "auditor", "trace_field", "purchasePrice")["facts"]


def test_publication_changes_fence_even_without_policy_update():
    from test_core import publish

    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    assert policy(["Продажи"], []).is_success
    assert read("access/version", "reader").status_code == 403
    original = read("access/version").json()
    sales = read("access/version", "sales_reader").json()
    assert sales["revision"] == original["revision"] == 1 and sales["version"] is None
    with tx() as c:
        system = c.execute("select data from systems where id='CRM'").fetchone()["data"]
    record = {k: system[k] for k in ["name", "owner_group", "external_id", "purpose"]}
    change = post(
        "changes?kind=systems&base=1", data={**record, "domain": "Новый"}
    ).json()["id"]
    assert publish(change) == 200
    assert read("access/version").json() == {**original, "revision": 2}
    assert read("access/version", "sales_reader").json() == {**sales, "revision": 2}
    for role in ["auditor", "sales_reader"]:
        assert read("systems/CRM", role).status_code == 404
