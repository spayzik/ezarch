from test_core import client, post

from apps.api.core import tx


def read(query="", role="analyst"):
    return client.get("/api/v1/quality" + query, headers={"X-Demo": role})


def test_quality_totals_match_owned_review_queues():
    assert read().status_code == 409
    post(
        "setup", data={"name": "Лаборатория", "domain": "Аудит", "demo": True}
    ).raise_for_status()
    for role in ("reader", "sales_reader", "sender", "director", "finance"):
        assert read(role=role).status_code == 403
    with tx() as c:
        c.execute("update systems set data=data-'owner_group' where id='ERP'")
        c.execute(
            "update systems set data=(data-'owner_group')||'{\"lifecycle\":\"archived\"}' where id='WMS'"
        )
        c.execute(
            "update fields set data=jsonb_set(data,'{master_id}',to_jsonb(%s::text)) where id='FLD-31'",
            ("WMS",),
        )
    result = read(role="architect").raise_for_status().json()
    counts = {x["metric"]: (x["issues"], x["total"]) for x in result["metrics"]}
    assert counts["owners"] == (1, 5)
    assert counts["origins"][0] >= 1
    assert result["rows"] == [
        {"key": "ERP", "label": "1С ERP", "context": None, "href": "/systems/ERP"}
    ]
    fields = read("?metric=origins").raise_for_status().json()["rows"]
    assert any(r["href"] == "/data/FLD-31" for r in fields)


def test_quality_pages_are_bounded_and_cover_each_key_once():
    post("setup", data={"name": "Лаборатория", "domain": "Аудит"}).raise_for_status()
    with tx() as c:
        c.execute("""insert into systems(id,data)
        select 'QA-'||g,jsonb_build_object('name','QA '||g)
        from generate_series(1,53) g""")
    seen = []
    after = ""
    for expected in [25, 25, 3]:
        result = read("?after=" + after).raise_for_status().json()
        assert len(result["rows"]) == expected
        seen.extend(r["key"] for r in result["rows"])
        after = result["next_after"]
    assert after is None
    assert len(set(seen)) == 53
