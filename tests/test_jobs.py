from test_core import client, post

from apps.api import worker
from apps.api.core import tx


def read(path):
    return client.get("/api/v1/jobs" + path, headers={"X-Demo": "analyst"}).json()


def test_cancellation_and_idempotency():
    body = {"files": {"systems.csv": "external_id,name"}}
    id = post("imports", data=body, key="first").json()["id"]
    assert post("imports", data=body, key="first").json()["id"] == id
    assert post("imports", data={"files": {}}, key="first").status_code == 409
    j = worker.claim()
    assert post(f"jobs/{id}/cancel", "reader").status_code == 409
    assert post(f"jobs/{id}/cancel").is_success
    worker.finish(j, "done", {"items": []})
    assert read(f"/{id}")["status"] == "cancelled"
    assert [r["status"] for r in read(f"/{id}/log")] == [
        "queued",
        "running",
        "cancelled",
    ]
    assert not worker.work()


def test_bounded_retry(monkeypatch):
    def fail(_):
        raise RuntimeError("internal detail")

    monkeypatch.setattr(worker, "process", fail)
    id = post("imports", data={"files": {}}).json()["id"]
    for attempt in range(1, 4):
        assert worker.work()
        row = read("")[0]
        assert row["attempt"] == attempt
        assert row["status"] == ("retry" if attempt < 3 else "failed")
        assert not worker.work()
        with tx() as c:
            c.execute("update jobs set available=now() where id=%s", (id,))
    assert not worker.work()
    assert "internal detail" not in str(read(f"/{id}"))


def test_import_job_exposes_existing_browser_project_after_retry():
    post("setup", data={"name": "Лаборатория", "domain": "Контроль"}).raise_for_status()
    rows = "external_id,name,domain,purpose,owner_group\nQA,QA,Контроль,Тест,ops\n"
    job = (
        post("imports", data={"files": {"systems.csv": rows}})
        .raise_for_status()
        .json()["id"]
    )
    assert worker.work()
    resource = f"/{job}"
    result = read(resource)["result"]
    path = f"imports/{job}/apply?base={result['base']}"
    draft = post(path, data=[0], key=f"job-{job}").raise_for_status().json()
    assert read(resource)["project_id"] == draft["id"]
    assert post(path, data=[0], key=f"job-{job}").json() == draft
    assert (
        client.get("/api/v1/jobs" + resource, headers={"X-Demo": "reader"}).status_code
        == 404
    )
