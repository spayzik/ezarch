from typing import Literal

from fastapi import Query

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


def register(api, User, DB):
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
