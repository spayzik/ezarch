"""Read-only synthetic fixtures served over real loopback HTTP and uploaded via the API."""

import base64
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest
from test_core import client, post

from apps.api import feeds, worker
from apps.api.core import tx

ROOT = Path("fixtures/feeds")
ROUTES = {
    "github": "/repos/lab/sales/contents/spec.json",
    "gitlab": "/api/v4/projects/13/repository/files/catalog.yaml",
    "jira": "/rest/api/3/issue/EA-1",
    "confluence": "/rest/api/content/9002",
    "prometheus": "/api/v1/query",
}


def get(api, role="analyst"):
    return client.get("/api/v1/" + api, headers={"X-Demo": role})


@pytest.fixture
def setup():
    post(
        "setup", data={"demo": True, "name": "Test", "domain": "Lab"}
    ).raise_for_status()


@pytest.fixture
def service():
    state = {"seen": [], "responses": {}, "acl": {}}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path)
            state["seen"].append(
                (
                    path.path,
                    parse_qs(path.query),
                    bool(self.headers.get("Authorization")),
                )
            )
            if path.path in state["acl"]:
                result = state["acl"][path.path](self.headers.get("Authorization"))
                if result != 200:
                    self.send_response(result)
                    self.end_headers()
                    return
            if path.path in state["responses"]:
                body = json.dumps(state["responses"][path.path].pop(0)).encode()
            else:
                target = next(
                    (k for k, v in ROUTES.items() if v == path.path), path.path[1:]
                )
                body = (ROOT / (target + ".json")).read_bytes()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        state["base"] = f"http://127.0.0.1:{server.server_port}"
        try:
            yield state
        finally:
            server.shutdown()


def config(server, kind, **kwargs):
    return dict(
        name=kind,
        kind=kind,
        environment="PROD",
        url=server["base"] + ROUTES.get(kind, "/" + kind),
        mode="test-http",
        **kwargs,
    )


def run(name, role="analyst", options=""):
    resp = post("feeds/" + name + options, role)
    assert resp.is_success, resp.text
    assert worker.work()
    row = next(x for x in get("feeds", role).json() if x["name"] == name)
    return row["history"][0]


def upload(kind):
    raw = (
        ROOT / (kind + (".xlsx" if kind.startswith("excel") else ".json"))
    ).read_bytes()
    return {
        "name": "lab-" + kind,
        "kind": "openapi" if kind == "swagger" else kind,
        "environment": "PROD",
        "observed_at": "2026-03-16T00:00:00Z",
        "content": base64.b64encode(raw).decode(),
    }


def test_native_files_without_master_changes(setup):
    for kind in (
        "swagger",
        "openapi",
        "gateway",
        "kafka",
        "kubernetes",
        "routes",
        "1c",
        "excel",
        "otel",
        "prometheus",
        "1c-actual",
        "excel-actual",
    ):
        data = upload(kind)
        role = "finance" if "actual" in kind else "analyst"
        preview = post("feed-files", role, data)
        assert preview.is_success, (kind, preview.text)
        assert preview.json()["preview_only"] and preview.json()["mode"] == "file"
        assert post("feed-files", role, dict(data, expected="bad")).status_code == 409
        data["expected"] = preview.json()["fingerprint"]
        one = post("feed-files", role, data)
        assert one.is_success, (kind, one.text)
        saved = one.json()
        assert not saved["repeated"]
        two = post("feed-files", role, data).json()
        assert (
            two["created"] == 0
            and two["repeated"]
            and two["snapshot"] == saved["snapshot"]
        )
        assert get("feed-snapshots/" + str(saved["snapshot"]), role).is_success
        assert (
            get("feed-snapshots/" + str(saved["snapshot"]), "reader").status_code == 403
        )
        if role == "finance":
            assert saved["preview"]["sum"] == "125.20"
            assert (
                get("feed-snapshots/" + str(saved["snapshot"]), "analyst").status_code
                == 404
            )
        if kind in ("swagger", "openapi"):
            assert (
                "requestBody" in saved["sample"][0]["schema"]
                and "responses" in saved["sample"][0]["schema"]
            )
        if kind == "kafka":
            assert saved["sample"][1]["consumers"] == []
        if kind == "kubernetes":
            assert saved["sample"][1]["node"] == "node-01"
        if kind == "routes":
            assert saved["sample"][0]["request"]["schema"][0]["name"] == "quantity"
        if kind == "prometheus":
            assert (
                saved["sample"][0]["per_second"] == 0.5
                and saved["sample"][0]["errors"] == 3
            )
        if kind == "otel":
            assert saved["sample"][1]["receiver"] is None
            assert "traceId" not in str(saved)
    with tx() as c:
        assert c.execute("select count(*) n from feed_snapshots").fetchone()["n"] == 12
        assert c.execute("select count(*) n from flows").fetchone()["n"] == 7
        assert c.execute("select count(*) n from fields").fetchone()["n"] == 10
        assert c.execute("select count(*) n from call_samples").fetchone()["n"] == 2
        assert not c.execute("select 1 from costs where kind='actual'").fetchone()


def test_http_native_set_and_private_acl(setup, service, monkeypatch):
    cfg = [config(service, x, revision="a" * 40) for x in ("github", "gitlab")]
    for kind, object_id in (("jira", "9001"), ("confluence", "9002")):
        cfg.append(
            config(service, kind, readers=["analyst"], private_object_id=object_id)
        )
        monkeypatch.setenv("EZ_FEED_READER_" + kind + "_analyst", "lab-reader")
        service["acl"][ROUTES[kind]] = lambda token: (
            200 if token == "Bearer lab-reader" else 403
        )
    cfg += [
        config(service, x)
        for x in ("otel", "prometheus", "gateway", "kafka", "kubernetes", "openapi")
    ]
    monkeypatch.setenv("EZ_FEEDS", json.dumps(cfg))
    monkeypatch.setenv("EZ_FEED_TOKEN_github", "synthetic")
    for item in cfg:
        kind = item["kind"]
        row = run(kind)
        assert row["status"] == "done", (kind, row)
        assert row["result"]["mode"] == "test-http"
        if kind in ("github", "gitlab"):
            assert row["result"]["sample"][0]["revision"] == "a" * 40
        if kind in ("jira", "confluence"):
            key = row["result"]["sample"][0]["key"]
            assert key not in str(get("review").json())
            ref = "feed-snapshots/" + str(row["result"]["snapshot"])
            assert get(ref).is_success and get(ref, "architect").status_code == 404
            item["readers"] = ["architect"]
            monkeypatch.setenv("EZ_FEEDS", json.dumps(cfg))
            assert (
                get(ref).status_code == 404 and get(ref, "architect").status_code == 404
            )
    assert service["seen"][0][1] == {"ref": ["a" * 40]} and service["seen"][0][2]
    assert any(
        q.get("query") == ['ezarch_calls_5m{environment="PROD"}']
        for _, q, _ in service["seen"]
    )
    assert "synthetic" not in get("feeds").text


def test_preview_pause_resume_and_pagination(setup, service, monkeypatch):
    cfg = [config(service, "kubernetes")]
    monkeypatch.setenv("EZ_FEEDS", json.dumps(cfg))
    settings = "feeds/kubernetes/settings"
    pause = {"paused": True, "seconds": 40}
    assert post(settings, "analyst", pause).status_code == 403
    feeds.tick()
    assert post(settings, "architect", pause).is_success
    assert not worker.work()
    feeds.tick()
    assert not worker.work()
    assert run("kubernetes", options="?check=true")["result"]["checked"]
    assert run("kubernetes", options="?preview=true")["result"]["preview_only"]
    assert not get("feeds").json()[0]["success"]
    assert not get("review").json()["rows"]
    assert post(settings, "architect", dict(pause, paused=False)).is_success
    base = json.loads((ROOT / "kubernetes.json").read_text())
    pages = [
        dict(
            base,
            items=base["items"][:1],
            metadata={"continue": "next", "resourceVersion": "203"},
        ),
        dict(base, items=base["items"][1:]),
    ]
    service["responses"]["/kubernetes"] = list(pages)
    feeds.tick()
    assert worker.work()
    assert len(get("review").json()["rows"]) == 2
    assert service["seen"][-1][1] == {"continue": ["next"]}
    service["responses"]["/kubernetes"] = [pages[0], pages[0]]
    assert run("kubernetes")["status"] == "failed"
    service["responses"]["/kubernetes"] = [
        pages[0],
        dict(pages[1], metadata={"resourceVersion": "204"}),
    ]
    assert run("kubernetes")["status"] == "failed"
    assert len(get("review").json()["rows"]) == 2


def test_reject_invalid_native_inputs_and_finance_scope(setup):
    for name in ("kubernetes", "prometheus", "otel", "1c", "excel", "gateway", "kafka"):
        data = upload(name)
        data["content"] = base64.b64encode(b'{"partial":true}').decode()
        assert post("feed-files", data=data).status_code == 422
    assert post("feed-files", data=upload("1c-actual")).status_code == 403
    with tx() as c:
        c.execute(
            "insert into finance_scopes(actor,domains,changed_by) values('finance',array['D'],'security')"
        )
    assert post("feed-files", "finance", upload("1c-actual")).status_code == 403
    assert get("feeds", "finance").status_code == 403


def test_manual_waits_for_tick_and_rechecks_after_lock(setup, service, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from time import monotonic, sleep

    item = config(service, "gateway")
    monkeypatch.setenv("EZ_FEEDS", json.dumps([item]))
    feed = feeds.feeds()[0]
    with ThreadPoolExecutor(max_workers=1) as pool:
        with tx() as c:
            c.execute("select pg_advisory_xact_lock(hashtext(%s))", (feed.actor,))
            future = pool.submit(post, "feeds/gateway")
            until = monotonic() + 5
            while not c.execute("""select 1 from pg_locks where locktype='advisory'
              and database=(select oid from pg_database where datname=current_database()) and not granted""").fetchone():
                assert not future.done() and monotonic() < until
                sleep(0.02)
        assert future.result(timeout=5).is_success
    assert post("feeds/gateway").status_code == 409
    assert worker.work() and not worker.work()
    assert len(service["seen"]) == 1


def test_survey_for_legacy_system_without_owner(setup):
    with tx() as c:
        c.execute("update systems set data=data-'owner_group' where id='ERP'")
    form = {
        "name": "ERP",
        "owner": "ops",
        "purpose": "Plan",
        "source": "owners",
        "domain": "D",
        "external_id": "ERP",
    }
    post("sources/survey", data=form).raise_for_status()
    row = get("review").json()["rows"][0]
    assert row["published"] == {"external_id": "ERP", "owner_group": None}
    assert not row["owner_conflict"]
    response = post(f"review/{row['id']}?action=owner", data={"note": "Сверено"})
    assert response.is_success, response.text
    assert "owner_group" not in get("systems/ERP").json()["data"]


def test_private_sources_disabled_without_explicit_reader_delegation(
    setup, service, monkeypatch
):
    cfg = [config(service, "jira", readers=["analyst"])]
    monkeypatch.setenv("EZ_FEEDS", json.dumps(cfg))
    assert not get("feeds").json()
    assert post("feeds/jira", "analyst").status_code == 403
    assert not service["seen"]


def test_delegated_acl_checked_for_cached_results_and_pending_job(
    setup, service, monkeypatch
):
    cfg = [config(service, "jira", readers=["analyst"], private_object_id="9001")]
    monkeypatch.setenv("EZ_FEEDS", json.dumps(cfg))
    monkeypatch.setenv("EZ_FEED_READER_jira_analyst", "lab-reader")
    response_code = 200
    service["acl"][ROUTES["jira"]] = lambda token: (
        response_code if token == "Bearer lab-reader" else 403
    )
    row = run("jira")
    snapshot = "feed-snapshots/" + str(row["result"]["snapshot"])
    assert get(snapshot).is_success
    assert post("feeds/jira?preview=true", "analyst").is_success
    for status in (401, 403, 404, 429, 500):
        response_code = status
        assert get(snapshot).status_code == 404
        assert get("feeds").json() == []
    assert worker.work()
    response_code = 200
    history = get("feeds").json()[0]["history"]
    assert history[0]["status"] == "failed"
    assert "sample" not in history[0]["result"]
    assert get(snapshot).is_success
    del cfg[0]["private_object_id"]
    monkeypatch.setenv("EZ_FEEDS", json.dumps(cfg))
    assert get(snapshot).status_code == 404
