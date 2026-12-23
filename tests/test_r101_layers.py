"""R10.1 E. Synthetic graph and context acceptance."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

from test_contracts import propose
from test_core import client, post, publish

from apps.api.core import tx


def read(url, role="analyst", status=200):
    response = client.get("/api/v1/" + url, headers={"X-Demo": role})
    assert response.status_code == status, response.text
    return response.json()


def setup():
    assert post(
        "setup", data={"demo": True, "name": "Control", "domain": "D"}
    ).is_success


def test_map_context_archive_and_permissions():
    setup()
    base = "graph/context?flow=F-A4&environment=PROD"
    first = read(base + "&field=FLD-41")
    assert first["flow"]["sender"] == "ESB" and first["contract"]["version"] == "2.1"
    assert {s["domain"] for s in first["systems"]} == {"Интеграции", "Продажи"}
    assert read(base + "&layer=signals")["gap"]
    assert read(base + "&layer=changes")["items"][0]["rev"] == 1
    assert "contract" not in read(base, "reader")
    read(base + "&field=FLD-41", "reader", 403)
    read(base + "&field=FLD-31", "analyst", 404)
    read(base, "sales_reader", 404)
    read(base + "&layer=costs", "analyst", 403)
    read(base + "&layer=state", "analyst", 403)
    read(base + "&layer=signals", "ops", 403)
    assert read(base + "&layer=state", "ops")["items"] == []
    costs = read(base + "&layer=costs", "director")["items"]
    assert len(costs) == 4 and all(
        x["value"] is None for x in costs if x["kind"] == "actual"
    )
    assert publish(propose("validUntil")) == 200
    assert read(base)["contract"]["version"] == "2.2"
    assert read(base + "&revision=1")["contract"]["version"] == "2.1"
    assert read(base + "&revision=1&layer=costs", "director")["items"] == []
    assert read(base + "&at=1999-01-01T00:00:00Z")["gap"]
    read(base + "&revision=1", "auditor", 404)
    with tx() as c:
        c.execute(
            "update audit_scope set domains=array(select distinct data->>'domain' from systems)"
        )
    read(base + "&revision=1", "auditor", 403)


def test_field_type_and_transfer_previews_never_publish():
    setup()
    body = {"field": "FLD-31", "revision": 1, "target_type": "String"}
    assert post("impact/field", "reader", body).status_code == 403
    assert post("impact/field", "analyst", {**body, "revision": 2}).status_code == 409
    preview = post("impact/field", "analyst", body).json()
    assert preview["before"]["type"] == "Decimal(18,2)"
    step = preview["paths"][0]["steps"][0]
    assert step["target"]["path"] == "purchasePrice" and step["owner"] == "bus"
    url = "impact/preview?system=CRM&replacement=CPQ&revision=1"
    numbers = {"migration": "1500000", "retirement": "500000", "extra_annual": "250000"}
    full = post(url, "director", numbers).json()
    assert (
        post(url, "director", {**numbers, "transfer": ["F-B1"]}).json()["economics"]
        is None
    )
    assert full["partial"] is False and full["affected"][0]["internal"]
    partial = post(
        url, "director", {**numbers, "retained": "50000", "transfer": ["F-B1"]}
    ).json()
    assert partial["partial"] and partial["affected"][0]["move"]
    assert partial["affected"][0]["processes"][0]["process"] == "Подготовка сделки"
    assert post(url, "director", {**numbers, "transfer": ["F-A4"]}).status_code == 422
    assert (
        read("state")["org"]["rev"] == 1
        and read("fields/FLD-31")["field"]["type"] == "Decimal(18,2)"
    )


def test_esb_capture_scope_replay_and_snapshot(monkeypatch):
    setup()
    monkeypatch.delenv("PROMETHEUS_URL", raising=False)
    monkeypatch.setenv("GRAFANA_URL", "http://127.0.0.1:3000")
    instance = {
        "id": "esb-01",
        "system": "ESB",
        "metric_label": "bus",
        "ttl": 120,
        "dashboard": "bus",
    }
    for env in ["PROD", "TEST"]:
        assert post(
            "health/instances", "ops", {**instance, "environment": env}
        ).is_success
    dep = {
        "provider": "esb-01",
        "consumer": "cpq-01",
        "service": "price",
        "process": "sell",
        "fallback": "reserve",
        "evidence": "DOC-1",
        "environment": "PROD",
        "flow": "F-A4",
    }
    assert post("operations/dependencies", "architect", dep).is_success
    assert post(
        "operations/dependencies",
        "architect",
        {**dep, "provider": "erp-01", "flow": "F-A2"},
    ).is_success
    stamp = datetime.now(UTC)
    failed = {
        "environment": "PROD",
        "instance": "esb-01",
        "classification": "Факт",
        "source": "MON-1",
        "occurred": stamp.isoformat(),
        "fact": "Signal",
        "flows": ["F-A4"],
        "up": 0,
    }
    assert post("health/events", "architect", failed).status_code == 403
    assert (
        post("health/events", "ops", {**failed, "environment": "TEST"}).status_code
        == 422
    )
    assert (
        post("health/events", "ops", {**failed, "flows": ["F-B1"]}).status_code == 422
    )
    new = post("health/events", "ops", failed).json()
    assert new["revision"] == 1 and post("health/events", "ops", failed).json() == new
    assert (
        post("health/events", "ops", {**failed, "source": "other"}).status_code == 409
    )
    assert post(
        "health/events", "ops", {**failed, "environment": "TEST", "flows": [], "up": 1}
    ).is_success

    def status(env):
        return next(
            x
            for x in read("health/instances?environment=" + env, "ops")["instances"]
            if x["id"] == "esb-01"
        )

    assert (
        status("PROD")["availability"] == "Отказ"
        and status("TEST")["availability"] == "Доступен"
    )
    routes = read("operations/impact?instance=esb-01&environment=PROD", "ops")
    assert len(routes["paths"]) == 2 and routes["paths"][0]["fallback"] == "reserve"
    assert routes["paths"][0]["alternatives"] == ["erp-01"]
    assert routes["paths"][1]["path"] == ["esb-01", "cpq-01", "crm-01"]
    url = "health/instances?environment=PROD&event_id=" + str(new["id"])
    read(url, "reader", 403)
    read(url.replace("PROD", "TEST"), "ops", 404)
    assert post(
        "health/events",
        "ops",
        {
            **failed,
            "occurred": (datetime.now(UTC) - timedelta(milliseconds=1)).isoformat(),
            "up": 1,
            "classification": "Восстановление",
        },
    ).is_success
    scoped = read("health/instances?environment=PROD&flow_id=F-A4", "ops")
    assert {x["system"] for x in scoped["instances"]} == {"ESB", "CPQ"}
    assert all(x["data"]["external_id"] == "F-A4" for x in scoped["paths"])
    assert status("PROD")["availability"] == "Доступен"
    snapshot = read(url, "architect")
    assert snapshot["captured"] and snapshot["instances"][0]["availability"] == "Отказ"
    assert snapshot["paths"][0]["data"]["external_id"] == "F-A4"
    params = parse_qs(urlsplit(snapshot["instances"][0]["grafana"]).query)
    assert int(params["to"][0]) - int(params["from"][0]) == 600000
    state = read("graph/context?flow=F-A4&environment=PROD&layer=state", "ops")["items"]
    assert len(state) == 2 and all(r["source"] == "MON-1" for r in state)
    with tx() as c:
        assert c.execute("select rev from org").fetchone()["rev"] == 1


def test_partial_transfer_continues_and_checks_selection_outside_first_page():
    setup()
    with tx() as c:
        c.execute("""
            insert into flows(id,data)
            select 'ZZ-'||lpad(n::text,3,'0'),
               data || jsonb_build_object('external_id','ZZ-'||lpad(n::text,3,'0'))
            from flows cross join generate_series(1,151) n where id='F-B1'
        """)
    url = "impact/preview?system=CRM&replacement=CPQ&revision=1"
    first = post(url, "director", {}).json()
    assert first["next_after"] and first["total"] > 150
    next_page = post(url + "&after=" + first["next_after"], "director", {}).json()
    assert any(r["external_id"] == "ZZ-151" for r in next_page["affected"])
    plan = post(url, "director", {"transfer": ["ZZ-151"]})
    assert plan.is_success and plan.json()["inputs"]["transfer"] == ["ZZ-151"]
