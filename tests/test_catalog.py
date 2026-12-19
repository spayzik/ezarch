from test_core import client, post

from apps.api.core import tx


def read(url, role="analyst"):
    return client.get("/api/v1/" + url, headers={"X-Demo": role})


def test_filters_and_cursor():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    first = read("catalog/systems?limit=2").json()
    second = read(
        "catalog/systems?limit=2&after=" + first["rows"][-1]["external_id"]
    ).json()
    assert (
        first["rows"]
        == read(
            "catalog/systems?limit=2&before=" + second["rows"][0]["external_id"]
        ).json()["rows"]
    )
    assert not first["has_previous"] and first["has_next"]
    assert read("catalog/systems?domain=Продажи").json()["total"] == 2
    assert read("catalog/systems", "sales_reader").json()["total"] == 2
    rows = read("catalog/flows?owner=bus&environment=PROD&transport=HTTP").json()
    assert rows["total"] == 7 and rows["interactions"] == 4
    assert read("catalog/flows?receiver=ERP").json()["total"] == 2
    assert read("catalog/fields", "reader").status_code == 403
    assert read("interactions/INT-142", "sales_reader").status_code == 404
    assert len(read("interactions").json()) == 4
    assert read("fields/FLD-31").json()["flow"]["external_id"] == "F-A3"
    assert read("changes/1", "reader").status_code == 403


def test_export_rechecks_scope_and_csv():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    assert post("systems/export", "sales_reader", ["CRM", "ERP"]).status_code == 409
    with tx() as c:
        c.execute(
            "update systems set data=data || jsonb_build_object('name','=1+1') where id='CRM'"
        )
    csv = post("systems/export", "sales_reader", ["CRM"])
    assert "'=1+1" in csv.text and "ERP" not in csv.text
