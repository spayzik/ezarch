"""Run with python -m scripts.benchmark on a fresh isolated database."""

import json
import os
import time
from statistics import quantiles
from fastapi.testclient import TestClient
from apps.api.main import app, tx

if os.environ.get("DB_NAME") != "ezarch_bench":
    raise RuntimeError("Use ezarch_bench")
with tx() as c:
    if not c.execute("select 1 from org").fetchone():
        c.execute("insert into org(id,name,domain) values(1,'Стенд','ИТ')")
        c.execute("""insert into systems(id,data)
  select id,jsonb_build_object('external_id',id,'name',id,'purpose','Тест','owner_group','demo','domain','Домен '||(n%8),'zone',case when n%10=0 then 'DMZ' else 'internal' end)
  from (select n,case when n=0 then 'ERP' else 'S'||n end id from generate_series(0,499)n) q""")
        c.execute("""insert into flows(id,data)
  select 'F'||n,jsonb_build_object('external_id','F'||n,'sender',case when n<=3000 then 'ERP' else 'S'||(1+n%499) end,'receiver','S'||(1+(n+1)%499),'environment','PROD','interaction_id','INT-'||n,'local_code','A'||n,'role','event','label','Обмен','interaction_name','Обмен '||n)
  from generate_series(1,10000)n""")
        c.execute(
            """insert into fields(id,data) select 'P'||n,jsonb_build_object('external_id','P'||n,'flow_id','F'||(1+n%10000),'path','value'||n,'master_id','ERP') from generate_series(1,100000)n"""
        )
    counts = [
        c.execute(f"select count(*) n from {k}").fetchone()["n"]
        for k in ("systems", "flows", "fields")
    ]
    assert counts == [500, 10000, 100000]
with TestClient(app) as client:
    times = []
    for _ in range(101):
        start = time.perf_counter()
        r = client.get(
            "/api/v1/graph/neighbors?system=ERP", headers={"X-Demo": "analyst"}
        )
        r.raise_for_status()
        assert r.json()["truncated"] and len(r.json()["neighbors"]) == 79
        times.append((time.perf_counter() - start) * 1000)
    print(
        json.dumps(
            {
                "counts": counts,
                "cold_ms": times[0],
                "warm_p95_ms": quantiles(times[1:], n=100)[94],
                "warm_requests": 100,
                "concurrency": 1,
                "errors": 0,
            },
            indent=2,
        )
    )
