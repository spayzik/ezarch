import math
import os
import time
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import HTTPException
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, Field

from .core import Jsonb, event, require, tx, who
from .identity import lock_current_role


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
        """select i.*,e.revision,e.source,e.up,e.recorded,
           coalesce(e.snapshot->>'team',s.data->>'owner_group') as team
           from incident i join instances x on (i.instance,i.environment)=(x.id,x.environment)
           join systems s on s.id=x.system left join incident_evidence e on e.event_id=i.id
           where i.environment=%s order by occurred,i.id""",
        (environment,),
    ).fetchall()


def incident_episodes(events):
    """Build episode boundaries from actual up observations in one environment."""
    opened, latest = {}, {}
    episodes = []
    for row in events:
        if row.get("up") not in (0, 1) or not row.get("source"):
            continue
        key = (row["environment"], row["instance"])
        if row["up"] == 0 and key not in opened:
            opened[key] = row
        elif row["up"] == 1 and key in opened:
            episode = incident_period(opened.pop(key), row)
            episodes.append(episode)
            latest[key] = episode
    for key, row in opened.items():
        episode = incident_period(row, None)
        episodes.append(episode)
        latest[key] = episode
    return episodes, list(latest.values())


def incident_period(start, recovered):
    return {
        "environment": start["environment"],
        "instance": start["instance"],
        "started_at": start["occurred"],
        "start_event": start["id"],
        "start_source": start["source"],
        "recovered_at": recovered["occurred"] if recovered else None,
        "recovery_event": recovered["id"] if recovered else None,
        "recovery_source": recovered["source"] if recovered else None,
        "observed_seconds": (
            int((recovered["occurred"] - start["occurred"]).total_seconds())
            if recovered
            else None
        ),
    }


def episode_at(episodes, event):
    return next(
        (
            period
            for period in reversed(episodes)
            if period["instance"] == event["instance"]
            and period["environment"] == event["environment"]
            and period["started_at"] <= event["occurred"]
            and (
                period["recovered_at"] is None
                or event["occurred"] <= period["recovered_at"]
            )
        ),
        None,
    )


def observe(instance, endpoint):
    if not endpoint:
        return {
            "status": "Источник не настроен",
            "availability": "Нет актуальных данных",
        }
    names = [
        "up",
        "ezarch_maintenance",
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
        payload = r.json()
        if (
            not isinstance(payload, dict)
            or payload.get("status", "success") != "success"
            or payload.get("error")
        ):
            raise ValueError("Ошибка запроса к источнику")
        rows = payload["data"]["result"]
        if not isinstance(rows, list):
            raise TypeError("Некорректный ответ источника")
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
            elapsed = time.time() - float(stamp)
            if not math.isfinite(elapsed) or elapsed < 0:
                continue
            age = math.ceil(elapsed)
            value = float(raw)
            if not math.isfinite(value) or (
                labels["__name__"] in ("up", "ezarch_maintenance")
                and value not in (0, 1)
            ):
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
        live = {
            v["value"]
            for v in values
            if v["name"] == "up" and v["age"] <= instance["ttl"]
        }
        availability = {
            frozenset({1}): "Доступен",
            frozenset({0}): "Отказ",
            frozenset(): "Нет актуальных данных",
        }.get(frozenset(live), "Противоречивые показатели")
        return {
            "availability": availability,
            "status": "Получены показатели" if values else "Нет наблюдений",
            "values": values,
        }
    except (
        httpx.HTTPError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        IndexError,
        OSError,
    ):
        return {"status": "Ошибка источника", "availability": "Нет актуальных данных"}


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


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    instance: str = Field(min_length=1, max_length=80)
    environment: Literal["PROD", "TEST", "DEV"]
    occurred: datetime
    fact: str = Field(min_length=1, max_length=600)
    classification: Literal["Факт", "Проверка", "Гипотеза", "Восстановление"]
    source: str = Field(min_length=1, max_length=180)
    up: int | None = Field(default=None, ge=0, le=1, strict=True)
    flows: list[str] = Field(default_factory=list, max_length=150)


def recorded_signal(row, signal, at):
    # A recorded operator check is independent from live Prometheus data.
    up = signal["up"]
    age = max(0, math.ceil((at - signal["occurred"]).total_seconds()))
    availability = (
        ("Доступен" if up else "Отказ")
        if up is not None and age <= row["ttl"]
        else "Нет актуальных данных"
    )
    return {
        "availability": availability,
        "status": "Проверка эксплуатации",
        "source": signal["source"],
        "event": signal["id"],
        "values": []
        if up is None
        else [
            {
                "name": "up",
                "value": up,
                "observed": signal["occurred"],
                "age": age,
                "status": "Устарело"
                if age > row["ttl"]
                else "Норма"
                if up
                else "Отказ",
            }
        ],
    }


def record(c, user, data):
    require(
        data.occurred.tzinfo and data.occurred <= datetime.now(UTC),
        "Нужна дата с часовым поясом не позднее текущего момента",
        422,
    )
    require(
        data.classification != "Гипотеза" or data.up is None,
        "Гипотеза не подтверждает доступность",
        422,
    )
    require(len(data.flows) == len(set(data.flows)), "Повтор потока", 422)
    rev = c.execute("select rev from org for share").fetchone()
    require(rev, "Реестр не создан", 409)
    instance = c.execute(
        """select x.*,s.data->>'owner_group' team from instances x
        join systems s on s.id=x.system where x.id=%s and x.environment=%s for share""",
        (data.instance, data.environment),
    ).fetchone()
    require(instance, "Нет экземпляра в этом окружении", 404)
    flows = c.execute(
        """select data from flows where id=any(%s) and data->>'environment'=%s and
        (sender=%s or receiver=%s) order by id for share""",
        (data.flows, data.environment, instance["system"], instance["system"]),
    ).fetchall()
    require(len(flows) == len(data.flows), "Нужны потоки этой системы и среды", 422)
    request = data.model_dump(mode="json")
    request["flows"] = sorted(data.flows)
    request["occurred"] = data.occurred.astimezone(UTC).isoformat()
    created = c.execute(
        """insert into incident(instance,environment,occurred,fact,classification)
            values(%s,%s,%s,%s,%s) on conflict do nothing returning id""",
        (
            data.instance,
            data.environment,
            data.occurred,
            data.fact,
            data.classification,
        ),
    ).fetchone()
    if not created:
        old = c.execute(
            """select i.id,e.revision,e.snapshot->'request' request from incident i
          left join incident_evidence e on e.event_id=i.id where i.instance=%s and i.environment=%s and i.occurred=%s""",
            (data.instance, data.environment, data.occurred),
        ).fetchone()
        require(
            old and old.pop("request") == request,
            "На этот момент зафиксированы другие сведения",
            409,
        )
        return old
    snapshot = {
        "request": request,
        "instance": instance,
        "team": instance["team"],
        "flows": [x["data"] for x in flows],
    }
    c.execute(
        """insert into incident_evidence(event_id,revision,source,up,snapshot,actor)
       values(%s,%s,%s,%s,%s,%s)""",
        (created["id"], rev["rev"], data.source, data.up, Jsonb(snapshot), who(user)),
    )
    event(
        c,
        user,
        "incident_observation",
        {"event": created["id"], "revision": rev["rev"]},
    )
    return {"id": created["id"], "revision": rev["rev"]}


def fresh_up(instance, signal):
    return [
        v
        for v in signal.get("values", ())
        if v["name"] == "up" and v["age"] <= instance["ttl"]
    ]


def map_state(instance, signal):
    """Report source availability separately from maintenance and saturation."""
    if (
        instance.get("operation_status") == "maintenance"
        and instance["environment"] == "PROD"
    ):
        return "Обслуживание"
    samples = fresh_up(instance, signal)
    if not samples:
        return "Нет данных"
    states = {v["value"] for v in samples}
    if states == {0}:
        return "Недоступна"
    maintenance = {
        v["value"]
        for v in signal.get("values", ())
        if v["name"] == "ezarch_maintenance" and v["age"] <= instance["ttl"]
    }
    if states == {1} and maintenance == {1}:
        return "Обслуживание"
    if (
        states != {1}
        or len(maintenance) > 1
        or any(
            v["status"] == "Деградация" and v["age"] <= instance["ttl"]
            for v in signal.get("values", ())
        )
    ):
        return "Есть проблемы"
    return "Работает"


def health_row(instance, signal, events):
    return {
        **instance,
        "grafana": grafana(instance, events),
        **signal,
        "state": map_state(instance, signal),
    }


class Capture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment: Literal["PROD", "TEST", "DEV"]
    instance: str = Field(min_length=1, max_length=80)
    expected: int = Field(ge=0, le=1, strict=True)
    flow: str | None = Field(default=None, min_length=1, max_length=150)


def capture(data, user):
    """An operator explicitly records a fresh measurement, never a diagnosis."""
    require(user == "ops")
    endpoint = os.getenv("PROMETHEUS_URL")
    require(endpoint, "Подключите источник мониторинга", 503)
    params = (data.instance, data.environment)
    query = "select * from instances where id=%s and environment=%s"
    with tx() as c:
        instance = c.execute(query, params).fetchone()
        require(instance, "Нет экземпляра в этой среде", 404)
    measured = observe(instance, endpoint)
    samples = fresh_up(instance, measured)
    require(
        {s["value"] for s in samples} == {data.expected},
        "Показания изменились или устарели. Обновите страницу.",
        409,
    )
    stamp = max(s["observed"] for s in samples)
    with tx() as c:
        lock_current_role(c, user)
        require(
            c.execute("select 1 from org for share").fetchone(), "Реестр не создан", 409
        )
        require(
            c.execute(query + " for update", params).fetchone() == instance,
            "Настройки изменились. Обновите страницу.",
            409,
        )
        require(
            0 <= (datetime.now(UTC) - stamp).total_seconds() <= instance["ttl"],
            "Измерение устарело. Обновите страницу.",
            409,
        )
        previous = c.execute(
            """
          select i.id,i.occurred,e.up,e.revision,e.snapshot from incident i
          join incident_evidence e on i.id=e.event_id where i.instance=%s and i.environment=%s
          and e.up is not null order by i.occurred desc,i.id desc limit 1""",
            params,
        ).fetchone()
        if previous:
            require(
                previous["occurred"] <= stamp,
                "В журнале уже есть более позднее измерение",
                409,
            )
            if previous["up"] == data.expected:
                require(
                    not data.flow
                    or any(
                        f["external_id"] == data.flow
                        for f in previous["snapshot"].get("flows", [])
                    ),
                    "Для другой связи добавьте событие с пояснением.",
                    409,
                )
                return {"id": previous["id"], "revision": previous["revision"]}
        return record(
            c,
            user,
            Observation(
                instance=data.instance,
                environment=data.environment,
                occurred=stamp,
                classification=("Восстановление" if previous else "Проверка")
                if data.expected
                else "Факт",
                source="Prometheus · up · " + instance["metric_label"],
                up=data.expected,
                fact="Сбор метрик возобновился"
                if data.expected and previous
                else "Метрики получены"
                if data.expected
                else "Сбор метрик прерван. Причина не установлена.",
                flows=[data.flow] if data.flow else [],
            ),
        )


def register(api, User, DB):
    @api.post("/health/check")
    def capture_metric(data: Capture, user=User):
        return capture(data, user)

    @api.post("/health/events")
    def add_event(data: Observation, user=User, c=DB):
        require(user == "ops")
        lock_current_role(c, user)
        return record(c, user, data)

    @api.post("/health/instances")
    def save(instance: Instance, user=User, c=DB):
        require(user == "ops")
        lock_current_role(c, user)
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
    def health(
        environment: str,
        event_id: int | None = None,
        flow_id: str | None = None,
        system: str | None = None,
        user=User,
    ):
        require(user in ("ops", "architect"))
        with tx() as c:
            rows = c.execute(
                """select i.*,s.data->>'operation_status' operation_status
                   from instances i join systems s on s.id=i.system
                   where i.environment=%s order by i.id""",
                (environment,),
            ).fetchall()
            events = timeline(c, environment)
            episodes, recent = incident_episodes(events)
            placements = c.execute(
                "select * from placements where environment=%s and ends is null order by id",
                (environment,),
            ).fetchall()
            effects = c.execute(
                """select e.proof,i.id as incident_id,i.instance,i.occurred,l.process,l.service,l.consumer,l.id service_id from incident_effects e join incident i on i.id=e.incident_id join operational_links l on l.id=e.service_id where i.environment=%s order by i.occurred""",
                (environment,),
            ).fetchall()
            if system:
                rows = [r for r in rows if r["system"] == system]
                included = {r["id"] for r in rows}
                events = [r for r in events if r["instance"] in included]
                recent = [r for r in recent if r["instance"] in included]
                effects = [r for r in effects if r["instance"] in included]
                placements = [r for r in placements if r["instance"] in included]
            if event_id is not None:
                selected = next((x for x in events if x["id"] == event_id), None)
                require(selected, "Нет события в выбранном окружении", 404)
                evidence = c.execute(
                    "select snapshot from incident_evidence where event_id=%s",
                    (event_id,),
                ).fetchone()
                saved = evidence["snapshot"] if evidence else None
                require(
                    not flow_id
                    or (
                        saved
                        and any(x["external_id"] == flow_id for x in saved["flows"])
                    ),
                    "Событие не относится к потоку",
                    404,
                )
                instance = (
                    saved["instance"]
                    if saved
                    else next(x for x in rows if x["id"] == selected["instance"])
                )
                signal = (
                    recorded_signal(instance, selected, selected["occurred"])
                    if saved
                    else {
                        "availability": "Нет актуальных данных",
                        "status": "Исторический снимок отсутствует",
                    }
                )
                return {
                    "historical": True,
                    "captured": bool(saved),
                    "incident_episode": episode_at(episodes, selected),
                    "events": events,
                    "placements": [],
                    "effects": [x for x in effects if x["incident_id"] == event_id],
                    "instances": [
                        {**instance, "grafana": grafana(instance, [selected]), **signal}
                    ],
                    "paths": [
                        {
                            "instance": instance["id"],
                            "data": flow,
                            "evidence": selected["source"],
                        }
                        for flow in saved["flows"]
                    ]
                    if saved
                    else [],
                }
            if flow_id:
                target = c.execute(
                    "select sender,receiver from flows where id=%s and data->>'environment'=%s",
                    (flow_id, environment),
                ).fetchone()
                require(target, "Поток не найден в выбранной среде", 404)
                rows = [
                    x
                    for x in rows
                    if x["system"] in (target["sender"], target["receiver"])
                ]
                included = {x["id"] for x in rows}
                recent = [period for period in recent if period["instance"] in included]
                events = [x for x in events if x["instance"] in included]
                placements = [x for x in placements if x["instance"] in included]
                effects = [x for x in effects if x["instance"] in included]
            paths = c.execute(
                """select p.instance,p.evidence,f.data from incident_paths p join flows f on f.id=p.flow
               where p.environment=%s and f.data->>'environment'=p.environment order by f.data->>'local_code'""",
                (environment,),
            ).fetchall()
        if system or flow_id:
            paths = [
                x
                for x in paths
                if x["instance"] in included
                and (not flow_id or x["data"]["external_id"] == flow_id)
            ]
        endpoint = os.getenv("PROMETHEUS_URL")
        latest = {x["instance"]: x for x in events if x["up"] is not None}
        response = {
            "instances": [
                health_row(
                    x,
                    recorded_signal(x, latest[x["id"]], datetime.now(UTC))
                    if not endpoint and x["id"] in latest
                    else observe(x, endpoint),
                    events,
                )
                for x in rows
            ],
            "events": events,
            "measured": bool(endpoint),
            "recent_incidents": recent,
            "placements": placements,
            "effects": effects,
            "paths": paths,
        }
        # An external request can outlast the role that authorized it.
        if endpoint and hasattr(user, "actor"):
            with tx() as c:
                lock_current_role(c, user)
        return response
