from concurrent.futures import ThreadPoolExecutor

from test_core import client, post, publish

from apps.api.core import tx


def setup_catalog():
    assert post("setup", data={"demo": True, "name": "Север", "domain": "D"}).is_success


def propose(name):
    data = {
        "external_id": "F-A4." + name,
        "flow_id": "F-A4",
        "path": name,
        "type": "Date",
        "required": "true",
        "nullable": "false",
        "master_id": "ERP",
        "contract_version": "2.2",
    }
    r = post("changes?kind=fields&base=1", data=data)
    assert r.is_success, r.text
    return r.json()["id"]


def history(role="analyst"):
    return client.get("/api/v1/contracts?flow=F-A4", headers={"X-Demo": role})


def test_archived_contract():
    setup_catalog()
    assert history("reader").status_code == 403
    original = history().json()[0]
    assert len(original["fields"]) == len(original["mappings"]) == 3
    assert publish(propose("validUntil")) == 200
    current, old = history().json()
    assert {f["contract_version"] for f in current["fields"]} == {"2.2"}
    assert len(current["fields"]) == 4 and len(current["mappings"]) == 3
    assert old == {**original, "current_version": False}
    url = "contracts/restore?flow=F-A4&revision=1&base="
    assert post(url + "2", "reader").status_code == 403
    assert post(url + "1").status_code == 412
    change = post(url + "2").json()["id"]
    assert history().json()[0] == current
    assert publish(change) == 200
    restored = history().json()
    assert [r["current_version"] for r in restored] == [True, False, False]
    assert restored[0]["fields"] == original["fields"]
    assert restored[0]["revision"] == 3
    assert restored[1]["mappings"] == current["mappings"]


def approve(i):
    for action, user in (
        ("submit", "analyst"),
        ("review", "sender"),
        ("review", "receiver"),
    ):
        assert post(f"changes/{i}/{action}", user).is_success


def test_concurrent_publication():
    setup_catalog()
    ids = [propose("first"), propose("second")]
    for i in ids:
        approve(i)
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(
                lambda i: post(f"changes/{i}/publish", "architect").status_code, ids
            )
        )
    assert sorted(results) == [200, 409]
    with tx() as c:
        assert c.execute("select count(*) n from outbox").fetchone()["n"] == 2
        assert (
            c.execute(
                "select count(*) n from contract_versions where flow='F-A4' and current_version"
            ).fetchone()["n"]
            == 1
        )


def test_approval_is_bound_to_content():
    setup_catalog()
    i = propose("date")
    approve(i)
    with tx() as c:
        c.execute("update changes set body='[]' where id=%s", (i,))
    assert post(f"changes/{i}/publish", "architect").status_code == 409
    assert len(history().json()) == 1


def test_historical_lineage():
    from apps.api.assistant import execute

    setup_catalog()
    with tx() as c:
        _, url = execute(c, "analyst", "impact_analysis", "Price")["facts"][0]
    assert url == "/contracts?flow=F-A4&revision=1"
    assert publish(propose("validUntil")) == 200

    def get(path):
        return client.get("/api/v1/" + path, headers={"X-Demo": "analyst"}).json()

    assert len(get(url[1:])[0]["fields"]) == 3
    for rev, expected in [(1, "2.1"), (2, "2.2")]:
        result = get(f"lineage?fieldId=FLD-31&revision={rev}&direction=downstream")
        assert result["paths"][0]["steps"][0]["target"]["contract_version"] == expected
    assert not get("lineage?fieldId=FLD-31&direction=upstream")["paths"]
    assert not get("lineage?fieldId=F-A4.validUntil")["paths"]
