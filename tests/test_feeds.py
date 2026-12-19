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
    url = f"peer-reviews/{proposal['id']}"
    flow = dict(
        external_id="F-A4",
        interaction_id="INT-142",
        interaction_name="Price",
        label="Response",
        local_code="A4",
        owner_group="bus",
        role="event",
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
        assert c.execute("select sender,receiver from flows").fetchall() == [
            dict(sender="ESB", receiver="CPQ")
        ]
        assert c.execute("select count(*) n from fields").fetchone()["n"] == 0
