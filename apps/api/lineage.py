from typing import Literal

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

from .core import field_roles, require, visible


def walk(c, field_id, revision, direction, user, offset=0, environment=None, depth=8):
    source = "scoped_contracts" if user == "auditor" else "contract_versions"
    # Traverse only field mappings captured in the same registry revision.
    c.execute("set local statement_timeout='2s'")
    rows = c.execute(
        f"""
    with recursive versions as (
      select distinct on (flow) flow,mappings from {source}
      where revision<=%s order by flow,revision desc
    ), edges as (
      select m->'source'->>'external_id' src,m->'target'->>'external_id' dst,m
      from versions cross join lateral jsonb_array_elements(mappings) m
      where m->>'origin'=flow and (%s::text is null or (
         exists(select 1 from {visible(user, "flows")} x where x.id=m->>'origin' and x.data->>'environment'=%s)
         and exists(select 1 from {visible(user, "flows")} y where y.id=m->>'destination' and y.data->>'environment'=%s)
      ))
    ), walk(node,dir,visited,steps) as (
      select %s::text,dir,array[%s::text],array[]::jsonb[] from unnest(%s::text[]) dir
      union all
      select e.next_id,w.dir,w.visited||e.next_id,w.steps||array[e.m]
      from walk w
      cross join lateral (
        select case when w.dir='upstream' then src else dst end next_id,m
        from edges where case when w.dir='upstream' then dst else src end=w.node
      ) e
      where not e.next_id=any(w.visited) and cardinality(w.steps)<=%s
    )
    select dir,visited,steps from walk where cardinality(steps)>0 order by cardinality(steps),dir,visited,steps limit 101 offset %s
    """,
        (
            revision,
            environment,
            environment,
            environment,
            field_id,
            field_id,
            ["upstream", "downstream"] if direction == "both" else [direction],
            depth,
            offset,
        ),
    ).fetchall()
    return {
        "revision": revision,
        "depth": depth,
        "deeper": any(len(x["steps"]) > depth for x in rows),
        "more": len(rows) > 100 and len(rows[100]["steps"]) <= depth,
        "truncated": len(rows) > 100 or any(len(x["steps"]) > depth for x in rows),
        "paths": [r for r in rows[:100] if len(r["steps"]) <= depth],
    }


class FieldChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    field: str = Field(min_length=1, max_length=256)
    target_type: str = Field(min_length=1, max_length=128)
    revision: int = Field(ge=1)
    offset: int = Field(0, ge=0)
    depth: int = Field(8, ge=1, le=32)


def register(api, User, DB):
    @api.post("/impact/field")
    def preview(data: FieldChange, user=User, c=DB):
        require(user in field_roles)
        org = c.execute("select rev from org for share").fetchone()
        require(
            org and data.revision == org["rev"],
            "Изменилась ревизия. Повторите проверку",
            409,
        )
        source = c.execute(
            f"""select p.data,f.data->>'environment' environment from {visible(user, "fields")} p
            join {visible(user, "flows")} f on f.id=p.flow where p.id=%s""",
            (data.field,),
        ).fetchone()
        require(source, "Поле недоступно", 404)
        require(
            data.target_type != source["data"]["type"], "Выберите другой тип поля", 422
        )
        report = walk(
            c,
            data.field,
            data.revision,
            "downstream",
            user,
            data.offset,
            source["environment"],
            data.depth,
        )
        ids = list(
            {e["target"]["flow_id"] for p in report["paths"] for e in p["steps"]}
        )
        flow_info = {
            r["id"]: r["data"]
            for r in c.execute(
                f"select id,data from {visible(user, 'flows')} where id=any(%s)", (ids,)
            )
        }
        processes = {}
        if user == "architect":
            for item in c.execute(
                """select flow,process,evidence,fallback from operational_links
                    where flow=any(%s) and environment=%s and ends is null order by id""",
                (ids, source["environment"]),
            ):
                processes.setdefault(item["flow"], []).append(item)
        for path in report["paths"]:
            for step in path["steps"]:
                flow = step["target"]["flow_id"]
                step.update(
                    owner=flow_info[flow].get("owner_group") or None,
                    consumer=flow_info[flow]["receiver"],
                    processes=processes.get(flow, []),
                )
        return {
            **report,
            "before": source["data"],
            "target_type": data.target_type,
            "environment": source["environment"],
            "hypothesis": "Проверить преобразование и совместимость у владельца потока. Наличие правила не доказывает отказ.",
        }

    @api.get("/lineage")
    def lineage(
        fieldId: str,
        revision: int | None = None,
        direction: Literal["both", "upstream", "downstream"] = "both",
        offset: int = Query(0, ge=0),
        depth: int = Query(8, ge=1, le=32),
        environment: str | None = None,
        user=User,
        c=DB,
    ):
        require(user in field_roles)
        org = c.execute("select rev from org").fetchone()
        require(
            org and (revision is None or 0 < revision <= org["rev"]),
            "Неизвестная ревизия",
            404,
        )
        require(
            user != "auditor" or revision is None or revision == org["rev"],
            "Нет доступа к архиву",
            403,
        )
        require(
            not environment or revision in (None, org["rev"]),
            "Историческая среда не зафиксирована",
            409,
        )
        return walk(
            c,
            fieldId,
            revision or org["rev"],
            direction,
            user,
            offset,
            environment,
            depth,
        )
