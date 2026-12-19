import math
import os
import time
from datetime import UTC, datetime

import httpx

from .core import require, tx


def seed(c):
    for env in ["PROD", "TEST"]:
        c.execute(
            "insert into instances select 'erp-01',%s,id,120 from systems where id='ERP' on conflict do nothing",
            (env,),
        )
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
    query = (
        '{__name__=~"'
        + "|".join(names)
        + '",instance="'
        + instance["id"]
        + '",environment="'
        + instance["environment"]
        + '"}'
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
                labels["instance"] != instance["id"]
                or labels["environment"] != instance["environment"]
                or labels["__name__"] not in names
            ):
                continue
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
                    "status": status,
                }
            )
        return {
            "status": "Получены показатели" if values else "Нет наблюдений",
            "values": values,
        }
    except (httpx.HTTPError, ValueError, TypeError, KeyError, OverflowError):
        return {"status": "Ошибка источника"}


def register(api, User, DB):
    @api.get("/health/instances")
    def health(environment: str, user=User):
        require(user in ("ops", "architect"))
        with tx() as c:
            rows = c.execute(
                "select * from instances where environment=%s", (environment,)
            ).fetchall()
            events = timeline(c, environment)
        return {
            "instances": [
                {**x, **observe(x, os.getenv("PROMETHEUS_URL"))} for x in rows
            ],
            "events": events,
        }
