from datetime import UTC, datetime, timedelta

from test_core import client, post, seed

from apps.api import monitoring
from apps.api.core import tx


def signal(value=1, age=0, status="Норма", **extra):
    return {
        "name": "up",
        "age": age,
        "observed": datetime.now(UTC) - timedelta(seconds=age),
        "value": value,
        "status": status,
        **extra,
    }


def test_state_needs_a_fresh_unambiguous_up_sample():
    instance = {"ttl": 10}
    state = lambda *values: monitoring.map_state(instance, {"values": values})
    assert state() == "Нет данных"
    assert state(signal()) == "Работает"
    assert state(signal(0)) == "Недоступна"
    assert state(signal(1), signal(0)) == "Есть проблемы"
    assert state(signal(0, age=11)) == "Нет данных"
    assert (
        state(signal(1), signal(0.94, name="cpu_ratio", status="Деградация"))
        == "Есть проблемы"
    )
    assert (
        state(signal(1), signal(0.94, age=11, name="cpu_ratio", status="Деградация"))
        == "Работает"
    )
    assert state(signal(0.94, name="cpu_ratio", status="Деградация")) == "Нет данных"
    assert state(signal(1), signal(1, name="ezarch_maintenance")) == "Обслуживание"
    assert state(signal(1), signal(1, age=11, name="ezarch_maintenance")) == "Работает"
    instance.update(operation_status="maintenance", environment="TEST")
    assert state(signal(1)) == "Работает"
    instance["environment"] = "PROD"
    assert state(signal(0)) == "Обслуживание"


def test_capture_and_restore_requires_real_sample_and_rights(monkeypatch):
    with tx() as c:
        seed(c, "enterprise")
    probe = {
        "id": "bus-monitor",
        "environment": "PROD",
        "system": "ESB",
        "ttl": 10,
        "metric_label": "bus-monitor",
    }
    assert post("health/instances", "ops", probe).is_success
    query = {
        "environment": "PROD",
        "instance": probe["id"],
        "expected": 0,
        "flow": "F-A4",
    }
    path = "health/check"
    monkeypatch.delenv("PROMETHEUS_URL", raising=False)
    assert post(path, "ops", query).status_code == 503
    monkeypatch.setenv("PROMETHEUS_URL", "http://127.0.0.1:19094")
    samples = []
    monkeypatch.setattr(monitoring, "observe", lambda row, url: {"values": samples})
    assert post(path, "reader", query).status_code == 403
    assert post(path, "architect", query).status_code == 403
    assert post(path, "ops", {**query, "environment": "TEST"}).status_code == 404
    assert post(path, "ops", query).status_code == 409
    samples.append(signal(0, age=11))
    assert post(path, "ops", query).status_code == 409
    samples.append(signal(0, age=5))
    assert post(path, "ops", {**query, "flow": "F-B1"}).status_code == 422
    assert post(path, "ops", {**query, "expected": 1}).status_code == 409
    opened = post(path, "ops", query)
    assert opened.is_success, opened.text
    samples.append(signal(0, age=3))
    assert post(path, "ops", query).json()["id"] == opened.json()["id"]
    samples.append(signal(1))
    assert post(path, "ops", query).status_code == 409
    samples[:] = [signal(1)]
    recovered = post(path, "ops", {**query, "expected": 1})
    assert recovered.is_success
    url = "/api/v1/health/instances?environment=PROD&flow_id=F-A4&event_id=" + str(
        opened.json()["id"]
    )
    body = client.get(url, headers={"X-Demo": "ops"}).json()
    assert body["incident_episode"]["recovery_event"] == recovered.json()["id"]
    assert body["instances"][0]["availability"] == "Отказ"
    assert body["paths"][0]["data"]["external_id"] == "F-A4"
    assert client.get(url, headers={"X-Demo": "reader"}).status_code == 403


def test_system_filter_preserves_signal_scope():
    with tx() as c:
        seed(c, "enterprise")

    def filtered(system):
        return client.get(
            "/api/v1/health/instances?environment=PROD&system=" + system,
            headers={"X-Demo": "ops"},
        ).json()

    erp = filtered("ERP")
    assert erp["instances"] and erp["events"]
    assert {row["system"] for row in erp["instances"]} == {"ERP"}
    empty = filtered("UNKNOWN")
    assert all(
        not empty[key]
        for key in [
            "instances",
            "events",
            "paths",
            "effects",
            "recent_incidents",
            "placements",
        ]
    )
    assert (
        client.get(
            "/api/v1/health/instances?environment=PROD&system=UNKNOWN&event_id="
            + str(erp["events"][0]["id"]),
            headers={"X-Demo": "ops"},
        ).status_code
        == 404
    )
