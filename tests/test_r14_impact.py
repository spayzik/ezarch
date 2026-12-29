from test_core import client, post, publish, tx


def read(path, role="analyst"):
    return client.get("/api/v1/" + path, headers={"X-Demo": role})


def start():
    assert post(
        "setup",
        data={"name": "Тест", "domain": "D", "dataset": "enterprise", "demo": True},
    ).is_success


def test_price_change_preview_and_versioned_contract():
    start()
    info = read("impact/options?flow=F-A4&revision=1").json()
    assert info["flow"] == "F-A4" and info["environment"] == "PROD"
    assert read("impact/options?flow=F-A4&revision=1", "reader").status_code == 403
    assert read("impact/options?flow=F-A4&revision=1", "auditor").status_code == 403
    assert (
        read("impact/options?flow=F-A4&revision=1&environment=TEST").status_code == 404
    )
    target = next(f for f in info["fields"] if f["path"] == "purchasePrice")
    assert target["origins"][0]["source"]["external_id"] == "FLD-31"
    params = {"field": "FLD-31", "target_type": "String", "revision": 1}
    forecast = post("impact/field", "analyst", params).json()
    first = forecast["paths"][0]["steps"][0]
    assert first["target"]["path"] == "purchasePrice" and first["risk"]
    assert first["process_links"][0]["sla"] and first["process_links"][0]["owner"]
    assert first["assignments"][0]["team"] == "bus"
    assert read("state").json()["org"]["rev"] == 1
    draft = {**params, "version": "2.2"}
    assert post("impact/field/propose", "architect", draft).status_code == 403
    change = post("impact/field/propose", "analyst", draft).json()["id"]
    assert read("fields/FLD-31").json()["field"]["type"] == "Decimal(18,2)"
    assert publish(change) == 200
    assert post("impact/field/propose", "analyst", draft).status_code == 409
    assert read("fields/FLD-31").json()["field"]["type"] == "String"
    before = read("lineage?fieldId=FLD-41&revision=1&direction=upstream").json()
    assert before["paths"][0]["steps"][0]["source"]["type"] == "Decimal(18,2)"
    diff = read("impact/changes?flow=F-A3&older=1&newer=2").json()
    assert any(
        r["subject"] == "Price" and "type" in r["changes"] for r in diff["differences"]
    )
    assert (
        read("impact/changes?flow=F-A3&older=1&newer=2", "auditor").status_code == 403
    )


def test_crm_scopes_and_draft():
    start()
    preview = "impact/preview?system=CRM&replacement=CPQ&revision=1"
    values = {
        "migration": "1500000",
        "retirement": "500000",
        "extra_annual": "250000",
        "transfer": ["F-B1"],
        "retained": "50000",
        "rationale": "Перенос расчёта",
    }
    plan = post(preview, "director", values).json()
    assert plan["affected"][0]["internal"] and plan["deadlines"]
    assert (
        len(plan["projection"]) == 3
        and plan["projection"][-1]["cumulative"] == plan["economics"]["net"]
    )
    saved = post(
        preview + "&save=true", "director", {**values, "expected": plan["fingerprint"]}
    ).json()
    assert read("portfolio", "finance").json()["plans"][0]["id"] == saved["id"]
    assert (
        read("impact/options?system=CRM&revision=1", "finance").json()["fields"] == []
    )
    assert (
        read("impact/options?system=CRM&revision=1", "architect").json()["routes"][0][
            "external_id"
        ]
        == "F-B1"
    )
    params = {
        "system": "CRM",
        "replacement": "CPQ",
        "revision": 1,
        "transfer": ["F-B1"],
        "environment": "PROD",
    }
    assert post("impact/transfer/propose", "analyst", params).status_code == 409
    assert post("impact/transfer/propose", "director", params).status_code == 403
    assert read("state").json()["org"]["rev"] == 1
    with tx() as c:
        c.execute(
            "insert into finance_scopes(actor,domains,changed_by) values('director',array['Учёт'],'security')"
        )
    assert read("impact/options?system=CRM&revision=1", "director").status_code == 404
    assert post(preview, "director", values).status_code == 404
