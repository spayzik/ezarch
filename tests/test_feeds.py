import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from datetime import datetime, UTC
from test_core import post, client
from apps.api.core import tx
from apps.api.feeds import tick
from apps.api.worker import work


def test_http_cycle(monkeypatch):
    post("setup", data={"demo": True, "name": "Стенд", "domain": "D"})
    state = [503, 2, 2, 3, 0]
    stamp = datetime.now(UTC).isoformat()

    class HTTP(BaseHTTPRequestHandler):
        def do_GET(self):
            value = state.pop(0)
            self.send_response(503 if value == 503 else 200)
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {
                        "complete": bool(value),
                        "observed_at": stamp,
                        "environment": "PROD",
                        "calls": [
                            {
                                "id": "bus",
                                "count": value,
                                "sender": "ESB",
                                "receiver": "DealSystem",
                            }
                        ],
                    }
                ).encode()
            )

    with ThreadingHTTPServer(("127.0.0.1", 0), HTTP) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setenv(
            "EZ_FEEDS",
            json.dumps(
                [
                    dict(
                        kind="calls",
                        name="traces",
                        environment="PROD",
                        url=f"http://127.0.0.1:{server.server_port}/calls",
                    )
                ]
            ),
        )

        def history():
            return client.get("/api/v1/feeds", headers={"X-Demo": "analyst"}).json()[0]

        tick()
        tick()
        assert post("feeds/traces", "reader").status_code == 403
        assert post("feeds/traces").status_code == 409
        assert work() and history()["history"][0]["status"] == "retry"
        assert not work()
        with tx() as c:
            c.execute("update jobs set available=now()")
        assert work() and history()["success"]
        tick()
        assert not work()
        for status in ("done", "done", "failed"):
            assert post("feeds/traces").is_success and work()
            assert history()["history"][0]["status"] == status
        assert "url" not in history()
        with tx() as c:
            assert c.execute("select count(*) n from call_samples").fetchone()["n"] == 2
            assert (
                c.execute(
                    "select count(*) n from proposals where source='calls/traces'"
                ).fetchone()["n"]
                == 1
            )
            assert c.execute("select count(*) n from flows").fetchone()["n"] == 7
        server.shutdown()


def test_empty_to_published_http(monkeypatch):
    from pathlib import Path
    from test_core import publish

    assert post("setup", data={"name": "Control", "domain": "D"}).is_success
    job = post(
        "imports",
        data={"files": {"systems.csv": Path("fixtures/systems.csv").read_text()}},
    ).json()["id"]
    assert work()
    change = post(f"imports/{job}/apply?base=0", data=list(range(6))).json()["id"]
    assert publish(change) == 200
    with tx() as c:
        assert (
            c.execute(
                "select count(*) n from systems where data->>'owner_group'<>''"
            ).fetchone()["n"]
            == 6
        )
    from apps.api.core import draft

    with tx() as c:
        aliases = [
            [
                "aliases",
                dict(
                    external_id=alias,
                    system_id=system,
                    alias=alias,
                    source="calls/bus",
                    environment="PROD",
                ),
            ]
            for alias, system in [("DealSystem", "CPQ"), ("ERP-01", "ERP")]
        ]
        alias_change = draft(c, "analyst", aliases, 1)
    assert publish(alias_change["id"]) == 200
    stamp = datetime.now(UTC).isoformat()

    class HTTP(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            prod = self.path == "/bus"
            self.wfile.write(
                json.dumps(
                    {
                        "complete": True,
                        "observed_at": stamp,
                        "environment": "PROD" if prod else "TEST",
                        "calls": [
                            {
                                "id": "a4",
                                "count": 20,
                                "sender": "ESB",
                                "receiver": "DealSystem",
                            },
                            {
                                "id": "a3",
                                "count": 20,
                                "sender": "ERP-01",
                                "receiver": "ESB",
                            },
                            {
                                "id": "unknown",
                                "count": 20,
                                "sender": "ERP",
                                "receiver": "Other",
                            },
                        ],
                    }
                ).encode()
            )

    with ThreadingHTTPServer(("127.0.0.1", 0), HTTP) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setenv(
            "EZ_FEEDS",
            json.dumps(
                [
                    dict(
                        kind="calls",
                        name=name,
                        environment=env,
                        url=f"http://127.0.0.1:{server.server_port}/{name}",
                    )
                    for name, env in [("bus", "PROD"), ("test", "TEST")]
                ]
            ),
        )
        tick()
        assert work() and work() and not work()
        server.shutdown()
    with tx() as c:
        rows = c.execute("select * from proposals").fetchall()
        resolved = {
            (r["environment"], r["evidence"]["title"]): [
                e["id"] for e in r["evidence"]["participants"]
            ]
            for r in rows
            if all(
                e["reason"] in ("ID", "алиас") for e in r["evidence"]["participants"]
            )
        }
        assert len(rows) == 6 and resolved == {
            ("PROD", "a4"): ["ESB", "CPQ"],
            ("PROD", "a3"): ["ERP", "ESB"],
        }
        assert c.execute("select count(*) n from flows").fetchone()["n"] == 0
        proposal = next(
            r
            for r in rows
            if r["environment"] == "PROD" and r["evidence"]["title"] == "a4"
        )

    def import_files(files, base):
        job = post("imports", data={"files": files}).json()["id"]
        assert work()
        preview = post(f"imports/{job}/preview").json()["result"]
        indices = list(range(len(preview["items"])))
        if indices:
            project = post(
                f"imports/{job}/apply?base={base}", data=indices, key=f"stage-{job}"
            ).json()["id"]
            assert publish(project) == 200
        return len(indices)

    flows = Path("fixtures/flows.csv").read_text().splitlines()
    assert (
        import_files(
            {"flows.csv": "\n".join(x for x in flows if not x.startswith("F-A4,"))}, 2
        )
        == 6
    )
    url = f"peer-reviews/{proposal['id']}"
    flow = dict(
        external_id="F-A4",
        interaction_id="INT-142",
        interaction_name="Запрос закупочной цены",
        label="Ответ в DealSystem",
        local_code="A4",
        owner_group="bus",
        role="response",
        reply_to="F-A1",
        transport="HTTP",
        format="JSON",
    )
    assert post(url + "/draft", data=flow).status_code == 409
    assert post(url + "/request?recipient=receiver").is_success
    assert post(
        url + "/answer", "receiver", dict(decision="confirm", note="Control")
    ).is_success
    assert post(url + "/draft", "receiver", flow).status_code == 403
    change = post(url + "/draft", data=flow).json()["id"]
    assert post(url + "/draft", data=flow).status_code == 409
    assert publish(change) == 200
    with tx() as c:
        assert c.execute(
            "select sender,receiver from flows where id='F-A4'"
        ).fetchall() == [dict(sender="ESB", receiver="CPQ")]
        assert c.execute("select count(*) n from fields").fetchone()["n"] == 0
    files = {f: Path("fixtures", f).read_text() for f in ("fields.csv", "mapping.csv")}
    assert import_files(files, 4) == 15
    assert import_files(files, 5) == 0

    def read(path, role="analyst"):
        response = client.get("/api/v1/" + path, headers={"X-Demo": role})
        assert response.is_success, response.text
        return response.json()

    assert [f["local_code"] for f in read("graph/route?flow=F-A4")["flows"]] == [
        "A1",
        "A2",
        "A3",
        "A4",
    ]
    routes = json.loads(Path("fixtures/routes.json").read_text())
    assert post("sources/routes", data=routes).json() == 3
    assert post("sources/routes", data=routes).json() == 0
    proposal = next(r for r in read("review")["rows"] if r["evidence"].get("new"))
    assert proposal["evidence"]["new"]["name"] == "validUntil"
    assert post(
        f"review/{proposal['id']}?action=draft&master=ERP&version=2.2"
    ).is_success
    assert len(read("contracts?flow=F-A4")[0]["fields"]) == 3
    path = read("lineage?fieldId=FLD-31&direction=downstream")["paths"][0]
    assert path["steps"][0]["target"]["path"] == "purchasePrice"

    # Explicit synthetic inputs for incident, assignments and financial baseline.
    from apps.api import monitoring, operations, portfolio, assignments

    with tx() as c:
        for module in (monitoring, operations, portfolio, assignments):
            module.seed(c)

    class Metrics(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {
                        "data": {
                            "result": [
                                {
                                    "metric": {
                                        "__name__": "up",
                                        "instance": "erp-01",
                                        "environment": env,
                                    },
                                    "value": [datetime.now(UTC).timestamp(), value],
                                }
                                for env, value in [("PROD", "0"), ("TEST", "1")]
                            ]
                        }
                    }
                ).encode()
            )

    with ThreadingHTTPServer(("127.0.0.1", 0), Metrics) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setenv("PROMETHEUS_URL", f"http://127.0.0.1:{server.server_port}")
        for env, status in [("PROD", "Отказ"), ("TEST", "Норма")]:
            observed = read("health/instances?environment=" + env, "ops")
            erp = next(x for x in observed["instances"] if x["id"] == "erp-01")
            assert erp["values"][0]["status"] == status
            assert bool(observed["effects"]) == (env == "PROD")
        server.shutdown()
    comparison = post(
        "impact/preview?system=CRM&replacement=CPQ&revision=5",
        "director",
        {
            "period": 2026,
            "migration": "1500000",
            "retirement": "500000",
            "extra_annual": "250000",
        },
    ).json()
    assert comparison["affected"][0]["local_code"] == "B1"
    estimate = read("licenses?period=2026", "director")[0]["estimate"]
    assert float(estimate["potential"]) == 1600000 and float(estimate["confirmed"]) == 0
    job = post(
        "assistant", data={"tool": "trace_field", "query": "Price", "revision": 5}
    ).json()["id"]
    assert work()
    fact, link = read(f"jobs/{job}")["result"]["facts"][0]
    assert "purchasePrice" in fact and link == "/contracts?flow=F-A4&revision=5"
    assert read(link[1:])[0]["version"] == "2.1"
    # A new demo client reads persisted decisions without sharing browser state.
    from fastapi.testclient import TestClient
    from apps.api.main import app

    with TestClient(app) as new:
        state = new.get("/api/v1/state", headers={"X-Demo": "analyst"}).json()
        assert state["org"]["rev"] == 5 and len(state["flows"]) == 7
