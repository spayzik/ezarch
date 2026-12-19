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
          group by 1 order by count(*) desc,1 limit 80 offset %s""",
            (system, system, system, system, environment, offset),
        ).fetchall()
        return {"neighbors": rows[:79], "truncated": len(rows) > 79}

    @api.get("/graph/groups")
    def group_flows(
        system: str,
        group: str,
        groupBy: Literal["neighbor", "domain", "interface"] = "neighbor",
        environment: str = "PROD",
        cursor: str = "",
        direction: Literal["both", "in", "out"] = "both",
        user=User,
        c=DB,
    ):
        match = {
            "domain": "coalesce(s.data->>'domain','—')",
            "interface": "coalesce(nullif(concat_ws(' · ',f.data->>'transport',f.data->>'format'),''),'—')",
            "neighbor": "s.id",
        }[groupBy]
        rows = c.execute(
            f"""select f.data from {visible(user, "flows")} f
           join {visible(user, "systems")} s on s.id=case when sender=%s then receiver else sender end
           where (sender=%s or receiver=%s) and f.data->>'environment'=%s and {match}=%s and f.id>%s
           and (%s='both' or (sender=%s)=(%s='out'))
           order by f.id limit 26""",
            (
                system,
                system,
                system,
                environment,
                group,
                cursor,
                direction,
                system,
                direction,
            ),
        ).fetchall()
        return {"rows": [x["data"] for x in rows[:25]], "truncated": len(rows) > 25}

    @api.get("/graph/route")
    def route(flow: str, user=User, c=DB):
        start = c.execute(
            f"select data from {visible(user, 'flows')} where id=%s", (flow,)
        ).fetchone()
        require(start, "Поток не найден", 404)
        d = start["data"]
        rows = c.execute(
            f"""select data from {visible(user, "flows")} where data->>'interaction_id'=%s and data->>'environment'=%s
               order by id=%s desc,data->>'local_code' limit 151""",
            (d["interaction_id"], d["environment"], flow),
        ).fetchall()
        ids = set()
        flows = []
        for r in rows:
            edge = r["data"]
            pair = {edge["sender"], edge["receiver"]}
            if len(ids | pair) > 80 or len(flows) >= 150:
                break
            ids.update(pair)
            flows.append(edge)
        systems = c.execute(
            f"select data from {visible(user, 'systems')} where id=any(%s) order by id",
            (list(ids),),
        ).fetchall()
        return {
            **related(c, user, [f["external_id"] for f in flows]),
            "flows": sorted(flows, key=lambda x: x["local_code"]),
            "systems": [s["data"] for s in systems],
            "truncated": len(flows) < len(rows),
        }
