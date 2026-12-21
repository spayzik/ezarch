from test_core import client, post

from apps.api.core import tx


def read(url, role="analyst"):
    response = client.get("/api/v1/" + url, headers={"X-Demo": role})
    assert response.is_success, response.text
    return response.json()


def setup():
    assert post(
        "setup", data={"name": "Control", "domain": "D", "demo": True}
    ).is_success


def test_route_large_group_backward_and_environment():
    setup()
    with tx() as c:
        c.execute("""insert into flows(id,data)
        select 'EX-'||n,jsonb_build_object('sender','ERP','receiver','ESB','external_id','EX-'||n,
          'interaction_id','Bulk','local_code','A'||n,'environment',case when n=0 then 'TEST' else 'PROD' end)
        from generate_series(0,200)n""")
    steps = "graph/path?interaction=Bulk"
    first = read(steps)
    last = read(steps + "&offset=150")
    assert first["truncated"] and not last["truncated"]
    assert [r["local_code"] for r in first["steps"] + last["steps"]] == [
        f"A{i}" for i in range(1, 201)
    ]
    assert [r["local_code"] for r in read(steps + "&environment=TEST")["steps"]] == [
        "A0"
    ]
    route = read("graph/route?flow=EX-200")
    assert route["truncated"] and len(route["flows"]) == 150
    assert route["flows"][-1]["local_code"] == "A200"
    group = "graph/groups?system=ERP&group=ESB&direction=out"
    pages = []
    cursor = ""
    while True:
        page = read(group + cursor)
        assert page["has_previous"] == bool(pages)
        ids = [f["external_id"] for f in page["rows"]]
        pages.append(ids)
        if not page["truncated"]:
            break
        cursor = "&cursor=" + ids[-1]
    assert [item for page in pages for item in page] == sorted(
        ["F-A3"] + [f"EX-{i}" for i in range(1, 201)]
    )
    while len(pages) > 1:
        page = read(group + "&before=" + pages.pop()[0])
        assert [f["external_id"] for f in page["rows"]] == pages[-1]
        assert page["truncated"] and page["has_previous"] == (len(pages) > 1)
    assert not read(group + "&before=F-A3", "sales_reader")["rows"]
    assert not read(steps, "auditor")["steps"]


def test_impact_pages_and_depth():
    setup()
    with tx() as c:
        c.execute("""insert into operational_links(provider,consumer,environment,service,process,fallback,evidence,actor,revision)
        select 'erp-01','cpq-01','PROD','test-'||n,'Process','None','test','architect',1
        from generate_series(1,110)n""")
    url = "operations/impact?instance=erp-01&environment=PROD"
    first = read(url + "&depth=1", "ops")
    last = read(url + "&depth=1&offset=100", "ops")
    assert first["more"] and not last["more"] and last["deeper"]
    assert len({p["id"] for p in first["paths"] + last["paths"]}) == 111
    deeper = read(url + "&depth=2&offset=100", "ops")
    assert all(len(p["steps"]) == len(p["ids"]) for p in deeper["paths"])
    assert len(deeper["paths"][-1]["steps"]) == 2
    assert not read(url.replace("PROD", "TEST"), "ops")["paths"]


def test_lineage_continue_and_cycle():
    setup()
    with tx() as c:
        c.execute("""insert into flows(id,data)
        select 'S-'||n,jsonb_build_object('sender','ERP','receiver','ESB',
          'external_id','S-'||n,'environment','PROD') from generate_series(0,12)n""")
        c.execute("""insert into fields(id,data)
        select 'P-'||n,jsonb_build_object('flow_id','S-'||n,'path','K','master_id','ERP','external_id','P-'||n,
        'contract_version','1') from generate_series(0,12)n""")
        c.execute("""insert into mapping(id,data)
        select 'M-'||n,jsonb_build_object('source_field','P-'||n,'target_field','P-'||((n+1)%13),
         'external_id','M-'||n,'rule','test') from generate_series(0,12)n""")
        c.execute(
            "select capture_contracts(array(select 'S-'||n from generate_series(0,12)n),1)"
        )
    url = "lineage?fieldId=P-0&direction=downstream"
    first = read(url)
    assert len(first["paths"]) == 8 and first["deeper"]
    rest = read(url + "&depth=16&environment=PROD")
    assert len(rest["paths"]) == 12 and not rest["truncated"]
    assert rest["paths"][-1]["visited"] == [f"P-{n}" for n in range(13)]
    assert not read(url + "&environment=TEST")["paths"]
    assert not read(url, "auditor")["paths"]


def test_stale_or_conflicting_up_does_not_prove_health(monkeypatch):
    from apps.api import monitoring

    monkeypatch.setattr(monitoring.time, "time", lambda: 1000)
    instance = {"id": "svc", "environment": "PROD", "ttl": 120}
    samples = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "data": {
                    "result": [
                        {
                            "metric": {
                                "__name__": name,
                                "instance": "svc",
                                "environment": env,
                            },
                            "value": [stamp, value],
                        }
                        for name, env, stamp, value in samples
                    ]
                }
            }

    monkeypatch.setattr(monitoring.httpx, "get", lambda *a, **kw: Response())

    def observe():
        return monitoring.observe(instance, "http://127.0.0.1")["availability"]

    samples.extend(
        [
            ("up", "TEST", 1000, 1),
            ("up", "PROD", 879.9, 1),
            ("cpu_ratio", "PROD", 998, 0.3),
            ("up", "PROD", 1000.1, 1),
        ]
    )
    assert observe() == "Нет актуальных данных"
    samples.append(("up", "PROD", 999, 0))
    assert observe() == "Отказ"
    samples.append(("up", "PROD", 999, 1))
    assert observe() == "Противоречивые показатели"


def test_prometheus_error_body_with_successful_http_cannot_prove_health(monkeypatch):
    from apps.api import monitoring

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "status": "error",
                "data": {
                    "result": [
                        {
                            "metric": {
                                "__name__": "up",
                                "instance": "x",
                                "environment": "PROD",
                            },
                            "value": [monitoring.time.time() - 1, "1"],
                        }
                    ]
                },
            }

    monkeypatch.setattr(monitoring.httpx, "get", lambda *a, **kw: Response())
    result = monitoring.observe(
        {"id": "x", "environment": "PROD", "ttl": 120}, "http://127.0.0.1"
    )
    assert result == {
        "status": "Ошибка источника",
        "availability": "Нет актуальных данных",
    }
