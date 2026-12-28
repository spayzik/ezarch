from datetime import datetime
from typing import Annotated, Literal

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

from .core import event, require, who
from .processes import affected

Label = Annotated[str, Field(min_length=1, max_length=180)]
Env = Literal["PROD", "TEST", "DEV"]


class Relation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    environment: Env
    evidence: Label


class Dependency(Relation):
    provider: Label
    consumer: Label
    service: Label
    process: Label
    fallback: Label
    flow: Label | None = None


class Placement(Relation):
    instance: Label
    resource: Label
    kind: Literal["database", "server", "queue", "cluster"]


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    service_id: int
    incident_id: int
    proof: Label


def seed(c):
    for instance, system in [("cpq-01", "CPQ"), ("crm-01", "CRM")]:
        c.execute(
            """insert into instances(id,environment,system,ttl,metric_label)
               select %s,'PROD',id,120,%s from systems where id=%s on conflict do nothing""",
            (instance, instance, system),
        )
    # Independent assertions, not inferred from the directions of the messages.
    c.execute("""insert into operational_links(provider,consumer,environment,service,process,flow,fallback,evidence,actor,revision,starts)
        select v.provider,v.consumer,'PROD',v.service,v.process,v.flow,v.fallback,'DEMO-SLA-01','demo',rev,'2026-12-01 00:00Z' from org
        cross join (values
        ('erp-01','cpq-01','Закупочная цена','Расчёт стоимости КП','F-A2','Без свежей цены расчёт приостанавливается'),
        ('cpq-01','crm-01','Расчёт предложения','Подготовка сделки','F-B1','Сделку можно сохранить как черновик')) v(provider,consumer,service,process,flow,fallback)
        where exists(select from flows where id=v.flow and data->>'environment'='PROD')
        and exists(select from instances where id=v.provider and environment='PROD')
        and exists(select from instances where id=v.consumer and environment='PROD')
        and not exists(select from operational_links where actor='demo' and service=v.service)
        on conflict do nothing""")
    c.execute("""insert into placements(instance,environment,resource,kind,evidence,actor,revision,starts)
       select 'erp-01','PROD','erp-db-01','database','DEMO-CMDB-01','demo',rev,'2026-12-01 00:00Z' from org
       where exists(select from instances where id='erp-01' and environment='PROD')
       and not exists(select from placements where actor='demo' and resource='erp-db-01') on conflict do nothing""")
    c.execute("""insert into incident_effects(incident_id,service_id,proof,actor)
      select i.id,l.id,'Контрольный запрос расчёта завершился ошибкой','demo'
      from incident i join operational_links l on i.instance=l.provider and i.environment=l.environment
      where l.actor='demo' and l.flow='F-A2' and i.fact='Ошибки расчёта цены' on conflict do nothing""")


def impact(c, instance, environment, at=None, depth=6, offset=0):
    c.execute("set local statement_timeout='2s'")
    rows = c.execute(
        """
    with recursive active as (
      select * from operational_links where environment=%s
      and starts<=coalesce(%s::timestamptz,now()) and (ends is null or ends>coalesce(%s::timestamptz,now()))
    ), chain(node,path,ids) as (
      select %s::text,array[%s::text],array[]::bigint[]
      union all
      select l.consumer,ch.path||l.consumer,ch.ids||l.id from chain ch join active l on l.provider=ch.node
      where not l.consumer=any(ch.path) and cardinality(ch.ids)<=%s
    ), limited as (
        select * from chain where cardinality(ids)>0
        order by cardinality(ids), ids limit 101 offset %s
    )
    select ch.path,ch.ids,l.*,s.data->>'owner_group' team,f.data->>'interaction_id' interaction,
        array(select distinct alt.provider from active alt where alt.consumer=l.consumer
          and alt.service=l.service and alt.process=l.process and not alt.provider=any(ch.path)
          order by alt.provider limit 11) alternatives,
        (select jsonb_agg(jsonb_build_object('provider',step.provider,'consumer',step.consumer,
            'service',step.service,'evidence',step.evidence,'process',step.process,'fallback',step.fallback,
            'team',step_system.data->>'owner_group') order by hop.num)
          from unnest(ch.ids) with ordinality as hop(id,num)
          join active step on step.id=hop.id
          join instances step_instance on step_instance.id=step.consumer and step_instance.environment=step.environment
          join systems step_system on step_system.id=step_instance.system) steps
      from limited ch join active l on l.id=ch.ids[cardinality(ch.ids)]
      join instances i on i.id=l.consumer and i.environment=l.environment
      join systems s on s.id=i.system left join flows f on f.id=l.flow and f.data->>'environment'=l.environment order by cardinality(ch.ids),ch.ids""",
        (environment, at, at, instance, instance, depth, offset),
    ).fetchall()
    return {
        "paths": [x for x in rows[:100] if len(x["ids"]) <= depth],
        "truncated": len(rows) > 100 or any(len(x["ids"]) > depth for x in rows),
        "depth": depth,
        "more": len(rows) > 100 and len(rows[100]["ids"]) <= depth,
        "deeper": any(len(x["ids"]) > depth for x in rows),
    }


def register(api, User, DB):
    @api.get("/operations/impact")
    def dependencies(
        instance: str,
        environment: Env,
        at: datetime | None = None,
        incident_id: int | None = None,
        depth: int = Query(default=6, ge=1, le=16),
        offset: int = Query(0, ge=0),
        user=User,
        c=DB,
    ):
        require(user in ("architect", "ops"))
        require(at is None or at.tzinfo, "Укажите часовой пояс", 422)
        require(
            c.execute(
                "select 1 from instances where id=%s and environment=%s",
                (instance, environment),
            ).fetchone(),
            "Экземпляр не найден",
            404,
        )
        if incident_id is not None:
            row = c.execute(
                "select occurred from incident where id=%s and instance=%s and environment=%s",
                (incident_id, instance, environment),
            ).fetchone()
            require(
                row and (at is None or row["occurred"] == at), "Событие не найдено", 404
            )
            at = row["occurred"]
        return {
            **impact(c, instance, environment, at, depth, offset),
            "processes": affected(c, instance, environment, at, incident_id),
        }

    @api.post("/operations/dependencies")
    def add(data: Dependency, user=User, c=DB):
        require(user == "architect")
        revision = c.execute("select rev from org for share").fetchone()["rev"]
        require(
            c.execute(
                "select count(*) n from instances where id=any(%s) and environment=%s",
                ([data.provider, data.consumer], data.environment),
            ).fetchone()["n"]
            == 2,
            "Требуются два разных экземпляра в одном окружении",
            422,
        )
        if data.flow:
            require(
                c.execute(
                    "select 1 from flows where id=%s and data->>'environment'=%s",
                    (data.flow, data.environment),
                ).fetchone(),
                "Нет потока в этом окружении",
                422,
            )
        row = c.execute(
            """insert into operational_links(provider,consumer,environment,service,process,flow,fallback,evidence,actor,revision)
        values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing returning id""",
            (
                data.provider,
                data.consumer,
                data.environment,
                data.service,
                data.process,
                data.flow,
                data.fallback,
                data.evidence,
                who(user),
                revision,
            ),
        ).fetchone()
        require(row, "Зависимость уже зарегистрирована", 409)
        event(c, user, "dependency", row["id"])
        return row

    @api.post("/operations/placements")
    def placement(data: Placement, user=User, c=DB):
        require(user == "ops")
        row = c.execute(
            """insert into placements(instance,environment,resource,kind,evidence,actor,revision)
          select i.id,i.environment,%s,%s,%s,%s,rev from org cross join instances i
          where i.id=%s and i.environment=%s on conflict do nothing returning id""",
            (
                data.resource,
                data.kind,
                data.evidence,
                who(user),
                data.instance,
                data.environment,
            ),
        ).fetchone()
        require(row, "Проверьте экземпляр и отсутствие дубликатов", 409)
        event(c, user, "placement", row["id"])
        return row

    @api.post("/operations/effects")
    def confirm(data: Proof, user=User, c=DB):
        require(user == "ops")
        row = c.execute(
            """insert into incident_effects(incident_id,service_id,proof,actor)
          select i.id,l.id,%s,%s from incident i join operational_links l on l.environment=i.environment and l.provider=i.instance
          where i.id=%s and l.id=%s and i.occurred>=l.starts and (l.ends is null or i.occurred<l.ends)
          and i.classification='Факт' on conflict do nothing returning incident_id""",
            (data.proof, who(user), data.incident_id, data.service_id),
        ).fetchone()
        require(row, "Факт не связан с этой зависимостью или уже подтверждён", 409)
        event(c, user, "incident_effect", row["incident_id"])
        return row

    @api.post("/operations/{kind}/{id}/end")
    def end(kind: Literal["placements", "dependencies"], id: int, user=User, c=DB):
        require(user == ("ops" if kind == "placements" else "architect"))
        table = "placements" if kind == "placements" else "operational_links"
        c.execute(f"update {table} set ends=now() where id=%s and ends is null", (id,))
        require(c.rowcount, "Связь не найдена или уже закрыта", 409)
        event(c, user, "end_" + kind, id)
        return True


def service_evidence(c, system):
    """Report observed impact at a specific incident, never infer outage from a flow."""
    incidents = c.execute(
        """select distinct i.id,i.instance,i.environment,i.occurred from incident i
     join instances s on (s.id,s.environment)=(i.instance,i.environment)
     join incident_effects e on i.id=e.incident_id
     where lower(s.system)=lower(%s) order by i.occurred desc limit 5""",
        (system,),
    ).fetchall()
    result = []
    for incident in incidents:
        paths = impact(
            c, incident["instance"], incident["environment"], incident["occurred"]
        )
        confirmed = {
            r["service_id"]: r["proof"]
            for r in c.execute(
                "select service_id,proof from incident_effects where incident_id=%s",
                (incident["id"],),
            )
        }
        for path in paths["paths"][:20]:
            result.append(
                {
                    "label": path["process"],
                    "service": path["service"],
                    "status": "Подтверждено" if path["id"] in confirmed else "Возможно",
                    "evidence": confirmed.get(path["id"], path["evidence"]),
                    "instance": incident["instance"],
                    "environment": incident["environment"],
                    "event": str(incident["id"]),
                    "occurred": incident["occurred"].isoformat(),
                }
            )
    return result
