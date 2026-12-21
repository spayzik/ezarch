import re

from fastapi import Query

from . import map_layers
from .core import columns, field_roles, require, roles, visible
from .operations import service_evidence


def register(api, User, DB):
    map_layers.register(api, User, DB)

    @api.get("/graph/path")
    def path(
        interaction: str,
        environment: str = "PROD",
        offset: int = Query(0, ge=0),
        user=User,
        c=DB,
    ):
        rows = c.execute(
            f"select data from {visible(user, 'flows')} where data->>'interaction_id'=%s and data->>'environment'=%s order by data->>'local_code' collate catalog_numeric,id limit 151 offset %s",
            (interaction, environment, offset),
        ).fetchall()
        return {"steps": [r["data"] for r in rows[:150]], "truncated": len(rows) > 150}

    @api.get("/search")
    def search(q: str, user=User, c=DB):
        usage = re.fullmatch(
            r"где\s+используется\s+(.+?)\s*[?]?", q.strip(), re.IGNORECASE
        )
        if usage:
            require(user in field_roles)
            return c.execute(
                f"""with matched as (
              select id from {visible(user, "fields")} where lower(data->>'path')=lower(%s)
            ), linked as (
              select id from matched union select dst from {visible(user, "mapping")} where src in (select id from matched)
            ) select 'fields' as kind,data from {visible(user, "fields")} where id in (select id from linked)
               order by id limit 25""",
                (usage[1].strip(" «»"),),
            ).fetchall()
        service = re.fullmatch(
            r"что\s+зависит\s+от\s+(.+?)\s*[?]?", q.strip(), re.IGNORECASE
        )
        if service:
            require(user in ("architect", "ops"))
            return [
                {"kind": "impact", "data": x}
                for x in service_evidence(c, service[1].strip(" «»"))
            ]
        result = c.execute(
            f"""select distinct 'systems' as kind,s.data from {visible(user, "systems")} s
            join aliases a on s.id=a.system_id where strpos(lower(a.alias),lower(%s))>0 limit 25""",
            (q,),
        ).fetchall()
        for k in columns:
            if k in ("fields", "mapping") and user not in field_roles:
                continue
            result.extend(
                c.execute(
                    f"select %s::text as kind,data from {visible(user, k)} where strpos(lower(data::text),lower(%s))>0 order by id limit 25",
                    (k, q),
                ).fetchall()
            )
        return list({(r["kind"], r["data"]["external_id"]): r for r in result}.values())

    @api.get("/audit")
    def history(user=User, c=DB):
        require(user in roles[1:5])
        return c.execute("select * from events order by id desc limit 100").fetchall()

    def collection(k):
        def read(cursor: str = "", user=User, c=DB):
            if k in ("fields", "mapping"):
                require(user in field_roles)
            return [
                r["data"]
                for r in c.execute(
                    f"select data from {visible(user, k)} where id>%s order by id limit 100",
                    (cursor,),
                )
            ]

        return read

    for k in columns:
        api.add_api_route("/" + k, collection(k), methods=["GET"], name=k)
