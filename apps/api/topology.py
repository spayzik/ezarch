from typing import Literal

from fastapi import Query

from .catalog import related
from .core import require, visible


def register(api, User, DB):
    @api.get("/graph/neighbors")
    def neighbors(
        system: str,
        environment: str = "PROD",
        groupBy: Literal["neighbor", "domain", "interface"] = "neighbor",
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=79, ge=1, le=499),
        user=User,
        c=DB,
    ):
        group = {
            "domain": "coalesce(s.data->>'domain','—')",
            "interface": "coalesce(nullif(concat_ws(' · ',e.data->>'transport',e.data->>'format'),''),'—')",
            "neighbor": "s.id",
        }[groupBy]
        rows = c.execute(
            f"""
        with edges as (
          select sender=%s outbound,case when sender=%s then receiver else sender end neighbor,data
          from {visible(user, "flows")} where (sender=%s or receiver=%s) and data->>'environment'=%s)
        select {group} neighbor, count(*) filter(where outbound) outgoing,
               count(*) filter(where not outbound) incoming,count(distinct s.id) as systems
          from edges e join {visible(user, "systems")} s on s.id=e.neighbor
          group by 1 order by count(*) desc,1 limit %s offset %s""",
            (system, system, system, system, environment, limit + 1, offset),
        ).fetchall()
        return {"neighbors": rows[:limit], "truncated": len(rows) > limit}

    @api.get("/graph/groups")
    def group_flows(
        system: str,
        group: str,
        groupBy: Literal["neighbor", "domain", "interface"] = "neighbor",
        environment: str = "PROD",
        cursor: str = "",
        before: str = "",
        direction: Literal["both", "in", "out"] = "both",
        user=User,
        c=DB,
    ):
        require(not (before and cursor), "Укажите один курсор", 422)
        reverse = bool(before)
        match = {
            "domain": "coalesce(s.data->>'domain','—')",
            "interface": "coalesce(nullif(concat_ws(' · ',f.data->>'transport',f.data->>'format'),''),'—')",
            "neighbor": "s.id",
        }[groupBy]
        rows = c.execute(
            f"""select f.data from {visible(user, "flows")} f
           join {visible(user, "systems")} s on s.id=case when sender=%s then receiver else sender end
           where (sender=%s or receiver=%s) and f.data->>'environment'=%s and {match}=%s and f.id {"<" if reverse else ">"} %s
           and (%s='both' or (sender=%s)=(%s='out'))
           order by f.id {"desc" if reverse else "asc"} limit 26""",
            (
                system,
                system,
                system,
                environment,
                group,
                before or cursor,
                direction,
                system,
                direction,
            ),
        ).fetchall()
        page = [x["data"] for x in rows[:25]]
        if reverse:
            page.reverse()
        return {
            "rows": page,
            "truncated": reverse or len(rows) > 25,
            "has_previous": len(rows) > 25 if reverse else bool(cursor),
        }

    @api.get("/graph/route")
    def route(flow: str, user=User, c=DB):
        start = c.execute(
            f"select data from {visible(user, 'flows')} where id=%s", (flow,)
        ).fetchone()
        require(start, "Поток не найден", 404)
        d = start["data"]
        rows = c.execute(
            f"""select data, row_number() over(order by data->>'local_code' collate catalog_numeric, id) step
               from {visible(user, "flows")} where data->>'interaction_id'=%s and data->>'environment'=%s
               order by id=%s desc,step limit 151""",
            (d["interaction_id"], d["environment"], flow),
        ).fetchall()
        ids = set()
        flows = []
        steps = {}
        for r in rows:
            edge = r["data"]
            pair = {edge["sender"], edge["receiver"]}
            if len(ids | pair) > 80 or len(flows) >= 150:
                break
            ids.update(pair)
            flows.append(edge)
            steps[edge["external_id"]] = r["step"]
        systems = c.execute(
            f"select data from {visible(user, 'systems')} where id=any(%s) order by id",
            (list(ids),),
        ).fetchall()
        return {
            **related(c, user, [f["external_id"] for f in flows]),
            "flows": sorted(flows, key=lambda x: steps[x["external_id"]]),
            "systems": [s["data"] for s in systems],
            "truncated": len(flows) < len(rows),
        }
