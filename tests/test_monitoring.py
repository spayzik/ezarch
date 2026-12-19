import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from test_core import client, post

from apps.api.core import tx
from apps.api.monitoring import observe, seed


def test_signals():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            rows = [
                {
                    "metric": {
                        "__name__": name,
                        "instance": "erp-01",
                        "environment": env,
                    },
                    "value": [time.time() - age, v],
                }
                for name, env, age, v in [
                    ("up", "TEST", 0, 0),
                    ("cpu_ratio", "PROD", 2, 0.94),
                    ("up", "PROD", 240, 0),
                ]
            ]
            self.wfile.write(json.dumps({"data": {"result": rows}}).encode())

    inst = {"id": "erp-01", "environment": "PROD", "ttl": 120}
    assert observe(inst, None)["status"] == "Источник не настроен"
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.handle_request, daemon=True)
        thread.start()
        values = observe(inst, url)["values"]
        assert [v["status"] for v in values] == ["Деградация", "Устарело"]
        thread.join(2)
    assert observe(inst, url)["status"] == "Ошибка источника"


def test_incident():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    with tx() as c:
        seed(c)
    for env, n in [("PROD", 6), ("TEST", 0)]:
        assert (
            len(
                client.get(
                    "/api/v1/health/instances?environment=" + env,
                    headers={"X-Demo": "ops"},
                ).json()["events"]
            )
            == n
        )
