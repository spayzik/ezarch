"""Versioned process register. Service availability is never proof of business impact."""

from typing import Annotated, Literal

from fastapi import Header, Query
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, Field

from .core import Jsonb, event, field_roles, require, who
from .identity import lock_current_role
from .initiatives import allowed_domains

READERS = ("architect", "analyst", "ops", "director")
Text = Annotated[str, Field(min_length=1, max_length=180)]
Identifier = Annotated[int, Field(gt=0, le=2**53 - 1)]
Codes = Annotated[list[Text], Field(max_length=500)]
Links = Annotated[list[Identifier], Field(max_length=500)]


class Process(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Text
    description: str = Field("", max_length=2000)
    domain: Text
    department: Text
    owner: Text
    criticality: Literal["Критическая", "Высокая", "Средняя", "Низкая"]
    status: Literal["Проект", "Действует", "Архив"]
    systems: Codes
    flows: Codes = []
    services: Links = []
    dependencies: Links = []
    stages: str = Field("", max_length=2000)
    participants: str = Field("", max_length=1000)
    risks: str = Field("", max_length=1500)
    inputs: str = Field("", max_length=1000)
    outputs: str = Field("", max_length=1000)
    documentation: Text
    sla: Text | None = None
    rto: int | None = Field(None, ge=0, le=525600)
    rpo: int | None = Field(None, ge=0, le=525600)


class Disruption(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    incident_id: Identifier
    revision: Identifier
    proof: Text


def flat(row):
    return {
        "id": row["id"],
        "revision": row["revision"],
        **{k: v for k, v in row["data"].items() if k in Process.model_fields},
    }


def check_reader(c, user):
    require(user in READERS)
    # A process can contain references across several domains, including older
    # versions and upstream processes. Never reveal those to scoped directors.
    if user == "director":
        require(allowed_domains(c, user) is None)


def search(c, user, q="", system=None, flow=None, offset=0):
    check_reader(c, user)
    rows = c.execute(
        """select * from business_processes p where
        (strpos(lower(concat_ws(' ',data->>'name',data->>'domain',data->>'owner',data->>'department',
            data->>'description',data->>'systems',data->>'flows')),lower(%s))>0)
        and (%s::text is null or data->'systems' ? %s)
        and (%s::text is null or data->'flows' ? %s)
        order by lower(data->>'name'),id limit 51 offset %s""",
        (q.strip(), system, system, flow, flow, offset),
    ).fetchall()
    return [flat(row) for row in rows]


def references(c, identifier, data, include_fields):
    result = {}
    result["routes"] = c.execute(
        """select id,sender,receiver,data->>'environment' environment,data->>'interaction_id' interaction
        from flows where id=any(%s) order by id""",
        (data["flows"],),
    ).fetchall()
    result["links"] = c.execute(
        """select id,service,provider,consumer,environment,flow,ends::text ends
        from operational_links where id=any(%s) order by id""",
        (data["services"],),
    ).fetchall()
    result["related"] = c.execute(
        """select id,data->>'name' name,id=any(%s) upstream,data->'dependencies' @> %s downstream
        from business_processes where id=any(%s) or data->'dependencies' @> %s order by id""",
        (
            data["dependencies"],
            Jsonb([identifier]),
            data["dependencies"],
            Jsonb([identifier]),
        ),
    ).fetchall()
    if include_fields:
        fields = c.execute(
            "select id,flow,data->>'path' path from fields where flow=any(%s) order by flow,id limit 101",
            (data["flows"],),
        ).fetchall()
        result["fields"] = fields[:100]
        result["more_fields"] = len(fields) > 100
    return result


def record(c, user, data, identifier=None, match=None, seed=False):
    require(user == "architect")
    lock_current_role(c, user)
    org = c.execute("select rev from org for share").fetchone()
    require(org, "Создайте организацию", 409)
    if identifier is not None:
        old = c.execute(
            "select * from business_processes where id=%s for update", (identifier,)
        ).fetchone()
        require(old, "Процесс не найден", 404)
        require(
            match == f'"{old["revision"]}"',
            "Процесс изменён. Сверьте данные с последней версией.",
            412,
        )
        require(
            identifier not in data.dependencies, "Нельзя зависеть от самого себя", 422
        )
    require(
        data.systems or data.status != "Действует",
        "Укажите систему действующего процесса",
        422,
    )
    for table, values, caption in (
        ("systems", data.systems, "системы"),
        ("flows", data.flows, "потоки"),
        ("business_processes", data.dependencies, "процессы"),
        ("operational_links", data.services, "сервисы"),
    ):
        if not values:
            continue
        found = c.execute(
            f"select id from {table} where id=any(%s) order by id for key share",
            (values,),
        ).fetchall()
        require(
            len(found) == len(values),
            "Есть неизвестные или повторяющиеся " + caption,
            422,
        )
    require(
        not c.execute(
            """select 1 from flows where id=any(%s) and
        not (sender=any(%s) and receiver=any(%s))""",
            (data.flows, data.systems, data.systems),
        ).fetchone(),
        "Укажите системы обеих сторон каждого потока",
        422,
    )
    require(
        not c.execute(
            """select 1 from operational_links l
        join instances p on (p.id,p.environment)=(l.provider,l.environment)
        join instances r on (r.id,r.environment)=(l.consumer,l.environment)
        where l.id=any(%s) and (l.ends is not null or not p.system=any(%s) or not r.system=any(%s)
        or (l.flow is not null and not l.flow=any(%s)))""",
            (data.services, data.systems, data.systems, data.flows),
        ).fetchone(),
        "Укажите активные сервисы, их системы и потоки",
        422,
    )
    payload = Jsonb(data.model_dump())
    try:
        if identifier is None:
            row = c.execute(
                "insert into business_processes(data) values(%s) returning id,revision",
                (payload,),
            ).fetchone()
        else:
            row = c.execute(
                "update business_processes set data=%s,revision=revision+1 where id=%s returning id,revision",
                (payload, identifier),
            ).fetchone()
    except UniqueViolation:
        require(False, "Процесс с таким названием уже есть в этом домене", 409)
    actor = "demo" if seed else who(user)
    # Preserve routing evidence for incident-time lookups even after master edits.
    snapshot_data = data.model_dump()
    snapshot = Jsonb({**snapshot_data, **references(c, row["id"], snapshot_data, True)})

    c.execute(
        """insert into process_revisions(id,revision,data,actor,architecture_revision,created)
        values(%s,%s,%s,%s,%s,case when %s then '2026-12-01 00:00Z'::timestamptz else clock_timestamp() end)""",
        (row["id"], row["revision"], snapshot, actor, org["rev"], seed),
    )
    event(c, actor, "process_revision", row)
    return row


def seed(c):
    if c.execute("select 1 from process_revisions where actor='demo'").fetchone():
        return
    systems = ["CRM", "CPQ", "ERP", "ESB", "MDM"]
    flows = ["F-A1", "F-A2", "F-A3", "F-A4", "F-B1", "F-C1"]
    if c.execute("select count(*) n from flows where id=any(%s)", (flows,)).fetchone()[
        "n"
    ] != len(flows):
        return
    services = [
        row["id"]
        for row in c.execute(
            "select id from operational_links where actor='demo' and ends is null and flow=any(%s) order by id",
            (flows,),
        )
    ]
    record(
        c,
        "architect",
        Process(
            name="Формирование коммерческого предложения",
            description="Без актуальной закупочной цены согласование предложения приостанавливается.",
            domain="Продажи",
            department="Отдел продаж",
            owner="Руководитель отдела продаж",
            criticality="Высокая",
            status="Действует",
            systems=systems,
            flows=flows,
            services=services,
            stages="Запрос клиента → проверка цены → расчёт → согласование",
            participants="Менеджер продаж, специалист по ценообразованию",
            risks="Если цены устарели, менеджер проверяет их до отправки предложения.",
            inputs="Сделка и закупочная цена",
            outputs="Коммерческое предложение",
            documentation="DEMO-SLA-01",
            sla="Доступность 99,9 % за месяц",
            rto=60,
            rpo=15,
        ),
        seed=True,
    )


def affected(c, instance, environment, at=None, incident_id=None):
    """Only direct system bindings in this environment, as known at occurrence."""
    rows = c.execute(
        """
    with latest as (
       select distinct on (id) id,revision,data from process_revisions
       where created<=coalesce(%s::timestamptz,clock_timestamp()) order by id,revision desc
    )
    select p.id,p.revision,p.data,i.system,d.proof,r.routes from latest p
    join instances i on i.id=%s and i.environment=%s and p.data->'systems' ? i.system
    cross join lateral (
      select coalesce(jsonb_agg(route),'[]'::jsonb) routes from jsonb_array_elements(p.data->'routes') route
      where route->>'environment'=i.environment and i.system in (route->>'sender',route->>'receiver')
    ) r
    left join process_disruptions d on (d.id,d.revision,d.incident_id)=(p.id,p.revision,%s)
    where p.data->>'status'='Действует' and
        (jsonb_array_length(r.routes)>0 or (jsonb_array_length(p.data->'flows')=0 and i.environment='PROD'))
    order by p.id""",
        (at, instance, environment, incident_id),
    ).fetchall()
    return [
        {
            **flat(row),
            "system": row["system"],
            "proof": row["proof"],
            "routes": row["routes"],
        }
        for row in rows
    ]


def register(api, User, DB):
    @api.get("/processes")
    def browse(
        q: str = Query("", max_length=180),
        system: str | None = None,
        flow: str | None = None,
        offset: int = Query(0, ge=0),
        user=User,
        c=DB,
    ):
        rows = search(c, user, q, system, flow, offset)
        return {"items": rows[:50], "more": len(rows) > 50}

    @api.get("/processes/services")
    def services(user=User, c=DB):
        require(user == "architect")
        return {
            "services": c.execute("""select id,service,provider,consumer,environment,flow
            from operational_links where ends is null order by service,id""").fetchall(),
            "processes": c.execute("""select id,data->>'name' name,data->>'domain' domain
            from business_processes order by name,id""").fetchall(),
        }

    @api.get("/processes/{identifier}")
    def detail(
        identifier: Identifier, revision: Identifier | None = None, user=User, c=DB
    ):
        check_reader(c, user)
        row = c.execute(
            """select * from process_revisions where id=%s and revision=coalesce(%s,revision)
            order by revision desc limit 1""",
            (identifier, revision),
        ).fetchone()
        require(row, "Версия процесса не найдена", 404)
        data = row["data"]
        result = flat(row)
        result["history"] = c.execute(
            "select revision,created,architecture_revision from process_revisions where id=%s order by revision desc",
            (identifier,),
        ).fetchall()
        if revision is None:
            result.update(references(c, identifier, data, user in field_roles))
        else:
            for key in ("routes", "links", "related"):
                result[key] = data.get(key, [])
            if user in field_roles:
                result["fields"] = data.get("fields", [])
                result["more_fields"] = data.get("more_fields", False)
        result["snapshot"] = revision is not None
        if user not in ("ops", "architect"):
            for service in result["links"]:
                del service["provider"], service["consumer"]
        return result

    @api.post("/processes")
    def create(data: Process, user=User, c=DB):
        return record(c, user, data)

    @api.put("/processes/{identifier}")
    def update(
        identifier: Identifier, data: Process, if_match: str = Header(), user=User, c=DB
    ):
        return record(c, user, data, identifier, if_match)

    @api.post("/processes/{identifier}/disruptions")
    def confirm(identifier: Identifier, data: Disruption, user=User, c=DB):
        require(user == "ops")
        lock_current_role(c, user)
        item = c.execute(
            "select * from incident where id=%s and classification='Факт'",
            (data.incident_id,),
        ).fetchone()
        require(item, "Нужен подтверждённый инцидент", 409)
        rows = affected(
            c, item["instance"], item["environment"], item["occurred"], item["id"]
        )
        require(
            any(
                row["id"] == identifier and row["revision"] == data.revision
                for row in rows
            ),
            "Процесс не относится к этому инциденту",
            409,
        )
        row = c.execute(
            """insert into process_disruptions(id,revision,incident_id,proof,actor)
            values(%s,%s,%s,%s,%s) on conflict do nothing returning id,revision,incident_id""",
            (identifier, data.revision, item["id"], data.proof, who(user)),
        ).fetchone()
        require(row, "Нарушение уже подтверждено", 409)
        event(c, user, "process_disruption", row)
        return row
