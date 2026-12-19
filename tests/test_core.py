from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apps.api.main import app, columns, seed, tx
from apps.api.worker import work

client = TestClient(app)


def post(path, role="analyst", data=None):
    return client.post(
        "/api/v1/" + path,
        json=data,
        headers={"X-Demo": role, "Idempotency-Key": "test"},
    )


@pytest.fixture(autouse=True)
def reset():
    import os

    assert os.environ["DB_NAME"] == "ezarch_test"
    with tx() as c:
        c.execute(
            "truncate org,changes,events,systems,flows,fields,mapping,jobs,applied restart identity"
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
    data = {"external_id": "X", "name": "A", "domain": "D", "purpose": "P", "owner_group": "sales"}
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
