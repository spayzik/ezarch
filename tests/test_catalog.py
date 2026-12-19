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


def test_ranked_catalog_3000():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    with tx() as c:
        c.execute("""insert into flows(id,data)
        select 'x'||i,jsonb_build_object('sender','ERP','receiver','CRM',
          'external_id','x'||i,'transport','bench','local_code',
          case when i%17=0 then '' else 'A'||(i%31) end)
        from generate_series(1,3000)i""")
    for direction, sign in [("asc", 1), ("desc", -1)]:
        url = f"catalog/flows?transport=bench&sort=local_code&dir={direction}&limit=97"
        expected = [
            "x" + str(i)
            for i in sorted(
                range(1, 3001),
                key=lambda i: (
                    i % 17 == 0,
                    sign * (i % 31) if i % 17 else 0,
                    "x" + str(i),
                ),
            )
        ]
        pages = []
        cursor = ""
        while True:
            page = read(url + cursor).json()
            ids = [r["external_id"] for r in page["rows"]]
            assert page["has_previous"] == bool(pages)
            pages.append(ids)
            if not page["has_next"]:
                break
            cursor = "&after=" + ids[-1]
        assert sum(pages, []) == expected
        while len(pages) > 1:
            page = read(url + "&before=" + pages.pop()[0]).json()
            assert [r["external_id"] for r in page["rows"]] == pages[-1]
            assert page["has_next"] and page["has_previous"] == (len(pages) > 1)
    assert read("catalog/flows?sort=path").status_code == 422
    assert read("catalog/systems?sort=name", "sales_reader").json()["total"] == 2
    assert read("catalog/fields?sort=contract_version").status_code == 200


def test_group_direction():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    url = "graph/groups?system=ERP&group=ESB&direction="
    for direction, key in [("in", "receiver"), ("out", "sender")]:
        rows = read(url + direction).json()["rows"]
        assert rows and all(f[key] == "ERP" for f in rows)
        assert not read(url + direction, "sales_reader").json()["rows"]
