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
                    "values": [[time.time() - age, v], [time.time() - 900, 0]],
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


def test_configuration(monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    monkeypatch.setenv("GRAFANA_URL", "http://127.0.0.1:3000")
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    target = {
        "id": "erp-01",
        "metric_label": "erp-a:9100",
        "environment": "PROD",
        "system": "ERP",
        "ttl": 90,
        "dashboard": "example",
    }
    assert post("health/instances", "reader", target).status_code == 403
    assert post("health/instances", "ops", target).is_success
    assert (
        post("health/instances", "ops", {**target, "system": "CPQ"}).status_code == 409
    )
    assert (
        post("health/instances", "ops", {**target, "id": "second"}).status_code == 409
    )

    def health(env):
        return client.get(
            "/api/v1/health/instances?environment=" + env, headers={"X-Demo": "ops"}
        ).json()

    prod = health("PROD")
    url = urlsplit(prod["instances"][0]["grafana"])
    assert url.path == "/d/example"
    query = parse_qs(url.query)
    assert query["var-instance"] == ["erp-a:9100"]
    assert int(query["to"][0]) - int(query["from"][0]) == 900000
    assert len(prod["paths"]) == 4
    assert not health("TEST")["paths"]
    assert health("TEST")["instances"][0]["ttl"] == 120
