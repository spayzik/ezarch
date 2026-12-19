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
