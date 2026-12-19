from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.main import app, columns, seed, tx
from apps.api.worker import work

client = TestClient(app)


def post(path, role="analyst", data=None, key=None):
    return client.post(
        "/api/v1/" + path,
        json=data,
        headers={
            "X-Demo": role,
            "Idempotency-Key": key or ("test" if path.startswith("imports/") else ""),
        },
    )


def publish(i):
    for step, role in [
        ("submit", "analyst"),
        ("review", "sender"),
        ("review", "receiver"),
        ("publish", "architect"),
    ]:
        r = post(f"changes/{i}/{step}", role)
        if step != "publish":
            assert r.is_success, r.text
    return r.status_code


def test_governance():
    assert post("setup", data={"name": "Test", "domain": "D"}).is_success
    path = "changes?kind=systems&base=0"
    data = {
        "external_id": "X",
        "name": "A",
        "domain": "D",
        "purpose": "P",
        "owner_group": "sales",
    }
    assert post(path, "reader", data).status_code == 403
    for _ in range(2):
        assert post(path, data=data).is_success
    assert post("changes/1/review").status_code == 403
    assert publish(1) == 200
    assert publish(2) == 409
    with tx() as c:
        assert c.execute("select count(*) n from systems").fetchone()["n"] == 1


def test_replay():
    files = {k: Path("fixtures", k + ".csv").read_text() for k in columns}
    for n in (28, 0):
        if n:
            assert post("setup", data={"name": "Север", "domain": "Продажи"}).is_success
        i = post("imports", data={"files": files}).json()["id"]
        assert work()
        data = post(f"imports/{i}/preview").json()["result"]
        assert len(data["items"]) == n
        if n:
            url = f"imports/{i}/apply?base=0"
            assert (
                post(
                    url,
                    data=[
                        next(
                            j
                            for j, (k, _) in enumerate(data["items"])
                            if k == "mapping"
                        )
                    ],
                ).status_code
                == 422
            )
            for _ in range(2):
                assert post(url, data=list(range(n))).json()["id"] == 1
            assert post(url, data=[1]).status_code == 409
            assert publish(1) == 200
    assert "Price" not in client.get("/api/v1/state", headers={"X-Demo": "reader"}).text
    with tx() as c:
        seed(c)


def test_expired_import_is_reclaimed():
    post("setup", data={"name": "Демо", "domain": "D"})
    source = Path("fixtures/systems.csv").read_text()
    job = post("imports", data={"files": {"systems.csv": source}}).json()["id"]
    with tx() as c:
        c.execute(
            "update jobs set status='running',attempt=1,lease=now()-interval '1 minute' where id=%s",
            (job,),
        )
    assert work()
    assert not work()
    with tx() as c:
        row = c.execute(
            "select attempt,status,result from jobs where id=%s", (job,)
        ).fetchone()
        assert row["attempt"] == 2 and row["status"] == "done"
        assert len(row["result"]["items"]) == 6
        assert c.execute("select count(*) n from changes").fetchone()["n"] == 0


def test_domain_scope():
    from apps.api.assistant import execute

    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    role = "sales_reader"

    def read(path):
        return client.get("/api/v1/" + path, headers={"X-Demo": role})

    assert {r["external_id"] for r in read("systems").json()} == {"CPQ", "CRM"}
    assert "ERP" not in read("state").text
    assert read("search?q=ERP").json() == []
    assert read("graph/neighbors?system=ERP").json()["neighbors"] == []
    assert read("graph/path?interaction=INT-142").json()["steps"] == []
    assert read("lineage?fieldId=FLD-31").status_code == 403
    with tx() as c:
        assert not execute(c, role, "search_catalog", "ERP")["facts"]
        assert not execute(c, role, "describe_flow", "A2")["facts"]


def test_group_drilldown():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})

    def get(path, role="analyst"):
        return client.get("/api/v1/graph/" + path, headers={"X-Demo": role})

    rows = get("neighbors?system=ERP&groupBy=domain").json()["neighbors"]
    group = next(x for x in rows if x["neighbor"] == "Интеграции")
    assert group["incoming"] == group["outgoing"] == 1
    assert (
        len(get("groups?system=ERP&groupBy=domain&group=Интеграции").json()["rows"])
        == 2
    )
    assert (
        get("groups?system=ERP&groupBy=domain&group=Интеграции", "sales_reader").json()[
            "rows"
        ]
        == []
    )
    assert get("route?flow=F-A4", "sales_reader").status_code == 404
    assert [r["local_code"] for r in get("route?flow=F-A4").json()["flows"]] == [
        "A1",
        "A2",
        "A3",
        "A4",
    ]
