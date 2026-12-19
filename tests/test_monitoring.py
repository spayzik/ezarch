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
    url = urlsplit(next(x["grafana"] for x in prod["instances"] if x["id"] == "erp-01"))
    assert url.path == "/d/example"
    query = parse_qs(url.query)
    assert query["var-instance"] == ["erp-a:9100"]
    assert int(query["to"][0]) - int(query["from"][0]) == 900000
    assert len(prod["paths"]) == 4
    assert not health("TEST")["paths"]
    assert health("TEST")["instances"][0]["ttl"] == 120


def test_evidence_and_dependency_graph():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})

    def get(path, role="ops"):
        return client.get("/api/v1/" + path, headers={"X-Demo": role})

    path = "operations/impact?instance=erp-01&environment="
    assert get(path + "PROD", "reader").status_code == 403
    assert not get(path + "TEST").json()["paths"]
    assert not get(path + "PROD&at=2026-01-01T00:00:00Z").json()["paths"]
    assert get(path + "PROD&depth=1").json()["truncated"]
    dependency = {
        "provider": "crm-01",
        "consumer": "erp-01",
        "environment": "PROD",
        "service": "test",
        "process": "cyclic",
        "fallback": "pause",
        "evidence": "DOC-1",
    }
    assert post("operations/dependencies", "ops", dependency).status_code == 403
    assert post("operations/dependencies", "architect", dependency).is_success
    assert post("operations/dependencies", "architect", dependency).status_code == 409
    assert (
        post(
            "operations/dependencies",
            "architect",
            {**dependency, "environment": "TEST"},
        ).status_code
        == 422
    )
    result = get(path + "PROD").json()
    assert not result["truncated"]
    rows = sorted(result["paths"], key=lambda x: len(x["ids"]))
    assert len(rows) == 2
    assert rows[-1]["path"] == ["erp-01", "cpq-01", "crm-01"]
    prod = get("health/instances?environment=PROD").json()
    assert prod["placements"][0]["resource"] == "erp-db-01"
    assert len(prod["effects"]) == 1 and prod["effects"][0]["consumer"] == "cpq-01"
    proof = {
        "service_id": rows[-1]["id"],
        "incident_id": prod["events"][0]["id"],
        "proof": "test",
    }
    assert post("operations/effects", "ops", proof).status_code == 409
