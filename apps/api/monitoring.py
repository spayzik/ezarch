import math
import os
import time
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import HTTPException
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field

from .core import event, require, tx


def seed(c):
    for env in ["PROD", "TEST"]:
        c.execute(
            "insert into instances(id,environment,system,ttl,metric_label,dashboard) select 'erp-01',%s,id,120,'erp-01','ezarch-erp' from systems where id='ERP' on conflict do nothing",
            (env,),
        )
    c.execute("""insert into incident_paths select 'erp-01','PROD',id,'Контрольный расчёт цены'
    from flows where data->>'interaction_id'='INT-142' and data->>'environment'='PROD'
    and exists(select 1 from instances where id='erp-01' and environment='PROD' and system='ERP')
    on conflict do nothing""")
    for n, (fact, classification) in enumerate(
        [
            ("Ошибки расчёта цены", "Факт"),
            ("Проверен INT-142 · A2 → A3", "Проверка"),
            ("Исчерпаны соединения БД ERP", "Факт"),
            ("Связь с релизом ERP", "Гипотеза"),
            ("Сопоставлены журналы пула до и после релиза", "Проверка"),
            ("Контрольный расчёт успешен", "Восстановление"),
        ]
    ):
        c.execute(
            """insert into incident(instance,environment,occurred,fact,classification)
  select id,environment,%s,%s,%s from instances where id='erp-01' and environment='PROD' on conflict do nothing""",
            (
                datetime(2026, 12, 19, 7, 10 + n, tzinfo=UTC),
                fact,
                classification,
            ),
        )


def timeline(c, environment):
    return c.execute(
        """select i.*,s.data->>'owner_group' as team from incident i join instances x on (i.instance,i.environment)=(x.id,x.environment) join systems s on s.id=x.system where i.environment=%s order by occurred""",
        (environment,),
    ).fetchall()


def observe(instance, endpoint):
    if not endpoint:
        return {"status": "Источник не настроен"}
    names = [
        "up",
        "cpu_ratio",
        "ram_ratio",
        "errors_total",
        "queue_depth",
        "latency_seconds",
        "db_connections_ratio",
        "gpu_ratio",
        "vram_ratio",
    ]
    target = instance.get("metric_label", instance["id"])
    query = (
        '{__name__=~"'
        + "|".join(names)
        + '",instance="'
        + target
        + '",environment="'
        + instance["environment"]
        + '"}[24h]'
    )
    try:
        r = httpx.get(
            endpoint.rstrip("/") + "/api/v1/query",
            params={"query": query},
            timeout=2,
            trust_env=False,
        )
        r.raise_for_status()
        rows = r.json()["data"]["result"]
        values = []
        for row in rows:
            labels = row["metric"]
            if (
                labels["instance"] != target
                or labels["environment"] != instance["environment"]
                or labels["__name__"] not in names
            ):
                continue
            if "values" in row:
                if not row["values"]:
                    continue
                stamp, raw = max(row["values"], key=lambda pair: float(pair[0]))
            else:
                stamp, raw = row["value"]
            age = int(time.time() - float(stamp))
            value = float(raw)
            if not math.isfinite(value) or age < 0:
                continue
            status = "Норма"
            if age > instance["ttl"]:
                status = "Устарело"
            elif labels["__name__"] == "up" and not value:
                status = "Отказ"
            elif labels["__name__"].endswith("_ratio") and value >= 0.9:
                status = "Деградация"
            elif (
                not labels["__name__"].endswith("_ratio") and labels["__name__"] != "up"
            ):
                status = "Без порога"
            values.append(
                {
                    "name": labels["__name__"],
                    "value": value,
                    "age": age,
                    "observed": datetime.fromtimestamp(float(stamp), UTC),
                    "status": status,
                }
            )
        return {
            "status": "Получены показатели" if values else "Нет наблюдений",
            "values": values,
        }
    except (httpx.HTTPError, ValueError, TypeError, KeyError, OverflowError):
        return {"status": "Ошибка источника"}


class Instance(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9._-]{1,80}$")
    system: str = Field(min_length=1, max_length=96)
    environment: Literal["PROD", "TEST", "DEV"]
    metric_label: str = Field(pattern=r"^[A-Za-z0-9._:-]{1,128}$")
    ttl: int = Field(ge=1, le=86400)
    dashboard: str = Field(default="", pattern=r"^[A-Za-z0-9_-]{0,40}$")


def grafana(row, events):
    url = os.getenv("GRAFANA_URL", "")
    host = urlsplit(url)
    if (
        host.scheme not in ("http", "https")
        or not host.hostname
        or host.username
        or host.password
        or host.query
        or host.fragment
        or not row["dashboard"]
    ):
        return None
    stamps = [
        int(x["occurred"].timestamp() * 1000)
        for x in events
        if x["instance"] == row["id"] and x["environment"] == row["environment"]
    ]
    values = {
        "var-instance": row["metric_label"],
        "var-environment": row["environment"],
        "from": min(stamps) - 300000 if stamps else "now-30m",
        "to": max(stamps) + 300000 if stamps else "now",
    }
    return url.rstrip("/") + "/d/" + row["dashboard"] + "?" + urlencode(values)


def register(api, User, DB):
    @api.post("/health/instances")
    def save(instance: Instance, user=User, c=DB):
        require(user == "ops")
        require(
            c.execute(
                "select 1 from systems where id=%s", (instance.system,)
            ).fetchone(),
            "Система не найдена",
            404,
        )
        try:
            row = c.execute(
                """insert into instances(id,environment,system,ttl,metric_label,dashboard)
            values(%s,%s,%s,%s,%s,%s) on conflict(id,environment) do update set ttl=excluded.ttl,
            dashboard=excluded.dashboard,metric_label=excluded.metric_label where instances.system=excluded.system returning id""",
                (
                    instance.id,
                    instance.environment,
                    instance.system,
                    instance.ttl,
                    instance.metric_label,
                    instance.dashboard,
                ),
            ).fetchone()
        except UniqueViolation as e:
            raise HTTPException(409, "Эта метка уже назначена") from e
        require(row, "Этот экземпляр уже связан с другой системой", 409)
        event(
            c,
            user,
            "monitoring",
            {"system": instance.system, "environment": instance.environment},
        )
        return row

    @api.get("/health/instances")
    def health(environment: str, user=User):
        require(user in ("ops", "architect"))
        with tx() as c:
            rows = c.execute(
                "select * from instances where environment=%s order by id",
                (environment,),
            ).fetchall()
            events = timeline(c, environment)
            placements = c.execute(
                "select * from placements where environment=%s and ends is null order by id",
                (environment,),
            ).fetchall()
            effects = c.execute(
                """select e.proof,i.id as incident_id,i.instance,i.occurred,l.process,l.service,l.consumer,l.id service_id from incident_effects e join incident i on i.id=e.incident_id join operational_links l on l.id=e.service_id where i.environment=%s order by i.occurred""",
                (environment,),
            ).fetchall()
            paths = c.execute(
                """select p.instance,p.evidence,f.data from incident_paths p join flows f on f.id=p.flow
               where p.environment=%s and f.data->>'environment'=p.environment order by f.data->>'local_code'""",
                (environment,),
            ).fetchall()
        return {
            "instances": [
                {
                    **x,
                    "grafana": grafana(x, events),
                    **observe(x, os.getenv("PROMETHEUS_URL")),
                }
                for x in rows
            ],
            "events": events,
            "placements": placements,
            "effects": effects,
            "paths": paths,
        }
