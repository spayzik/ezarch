import csv
import io
from typing import Literal

from fastapi import Query, Response

from .core import columns, field_roles, require, roles, visible

SORT_KEYS = {
    "systems": {"name", "external_id", "domain", "owner_group", "lifecycle"},
    "flows": {
        "local_code",
        "interaction_name",
        "sender",
        "receiver",
        "environment",
        "transport",
        "owner_group",
    },
    "fields": {"path", "flow_id", "type", "master_id", "contract_version"},
}


def related(c, user, flows):
    if user not in field_roles or not flows:
        return {"fields": [], "mapping": [], "more_fields": False}
    rows = c.execute(
        f"""select data from {visible(user, "fields")} where flow=any(%s)
        order by array_position(%s::text[],flow),id limit 151""",
        (flows, flows),
    ).fetchall()
    fields = {r["data"]["external_id"]: r["data"] for r in rows[:150]}
    links = c.execute(
        f"""select data from {visible(user, "mapping")} where src=any(%s) or dst=any(%s) order by id limit 151""",
        (list(fields), list(fields)),
    ).fetchall()
    missing = {
        r["data"][key] for r in links[:150] for key in ("source_field", "target_field")
    } - set(fields)
    if missing:
        fields.update(
            {
                r["id"]: r["data"]
                for r in c.execute(
                    f"select id,data from {visible(user, 'fields')} where id=any(%s)",
                    (list(missing),),
                ).fetchall()
            }
        )
    return {
        "fields": list(fields.values()),
        "mapping": [r["data"] for r in links[:150]],
        "more_fields": len(rows) > 150 or len(links) > 150,
    }


def register(api, User, DB):
    @api.get("/catalog/{kind}")
    def browse(
        kind: Literal["systems", "flows", "fields"],
        q: str = "",
        domain: str = "",
        owner: str = "",
        environment: str = "",
        sender: str = "",
        receiver: str = "",
        transport: str = "",
        lifecycle: Literal["", "archived", "active"] = "",
        missing: Literal["", "owner", "fields"] = "",
        sort: str = "",
        dir: Literal["asc", "desc"] = "asc",
        after: str = "",
        before: str = "",
        limit: int = Query(default=30, ge=1, le=100),
        user=User,
        c=DB,
    ):
        table = visible(user, kind)
        clauses = []
        args = []
        if missing:
            require(user == "analyst")
            require(
                (kind, missing) in (("systems", "owner"), ("flows", "fields")),
                "Неизвестный фильтр",
                422,
            )
            clauses.append(
                "nullif(trim(r.data->>'owner_group'),'') is null"
                if missing == "owner"
                else "not exists(select 1 from fields p where p.flow=r.id)"
            )
        if q.strip():
            terms = {
                "systems": [
                    "name",
                    "full_name",
                    "purpose",
                    "description",
                    "domain",
                    "owner_group",
                ],
                "flows": [
                    "interaction_id",
                    "interaction_name",
                    "sender",
                    "receiver",
                    "local_code",
                    "label",
                    "owner_group",
                ],
                "fields": ["path", "type", "master_id", "flow_id"],
            }[kind]
            expressions = ["r.id"] + [f"r.data->>'{key}'" for key in terms]
            predicate = (
                f"strpos(lower(concat_ws(' ',{','.join(expressions)})),lower(%s))>0"
            )
            if kind=="flows":
                # Combine names and codes from the already authorized endpoints.
                systems = visible(user, "systems")
                expressions.extend(["src.data->>'name'","dst.data->>'name'","r.data->>'environment'"])
                predicate=f"""exists(select 1 from {systems} src join {systems} dst on dst.id=r.receiver
                    where src.id=r.sender and strpos(lower(concat_ws(' ',{','.join(expressions)}) collate catalog_numeric),lower(%s collate catalog_numeric))>0)"""
                q=q.replace("→"," ").replace("->"," ")
                q=" ".join(q.split())
            args.append(q.strip())
            if kind == "systems":
                predicate += " or exists(select from aliases where system_id=r.id and strpos(lower(alias),lower(%s))>0)"
                args.append(q.strip())
            clauses.append("(" + predicate + ")")
        for key, value in (
            ("domain", domain),
            ("owner_group", owner),
            ("environment", environment),
            ("sender", sender),
            ("receiver", receiver),
            ("transport", transport),
        ):
            if value:
                clauses.append(f"r.data->>'{key}'=%s")
                args.append(value)
        if lifecycle:
            clauses.append("coalesce(r.data->>'lifecycle','active')=%s")
            args.append(lifecycle)
        filters = " and ".join(clauses) or "true"
        totals = c.execute(
            f"select bool_or(r.id=%s) cursor_found,count(*) total,count(distinct r.data->>'interaction_id') interactions from {table} r where {filters}",
            (before or after, *args),
        ).fetchone()
        require(not (before and after), "Укажите один курсор", 422)
        found = totals.pop("cursor_found")
        reset = bool(before or after) and not found
        if reset:
            before = after = ""
        desc = bool(before)
        extra = "r.id<%s" if desc else "r.id>%s"
        order = "desc" if desc else "asc"
        if sort:
            require(sort in SORT_KEYS[kind], "Неизвестный столбец", 422)
            value = f"nullif(btrim(r.data->>'{sort}'),'')"
            if sort == "lifecycle":
                value = f"coalesce({value},'active')"
            # Rank only visible IDs. Reverse traversal reverses the complete order,
            # including null placement and the unique tie breaker.
            sql = f"""
                with ranked as materialized (
                  select r.id,row_number() over (
                    order by {value} collate catalog_numeric {dir} nulls last,r.id
                  ) pos from {table} r where {filters}
                ), page as (
                  select id,pos from ranked
                  where pos {"<" if desc else ">"} coalesce(
                    (select pos from ranked where id=%s),0)
                  order by pos {order} limit %s
                )
                select r.data from page join {table} r using(id) order by pos {order}
            """
        else:
            sql = f"select r.data from {table} r where {filters} and {extra} order by r.id {order} limit %s"
        rows = c.execute(sql, (*args, before or after, limit + 1)).fetchall()
        # A stale link may also name the very first/last item at the wrong end.
        if not rows and totals["total"] and (before or after):
            reset = True
            before = after = ""
            desc = False
            if not sort:
                sql = f"select r.data from {table} r where {filters} and r.id>%s order by r.id limit %s"
            else:
                sql = f"select r.data from {table} r where {filters} and r.id>%s order by {value} collate catalog_numeric {dir} nulls last,r.id limit %s"
            rows = c.execute(sql, (*args, "", limit + 1)).fetchall()
        contents = [r["data"] for r in rows[:limit]]
        if desc:
            contents.reverse()
        return {
            **totals,
            "cursor_reset": reset,
            "rows": contents,
            "has_previous": len(rows) > limit if desc else bool(after),
            "has_next": bool(before) if desc else len(rows) > limit,
        }

    @api.post("/systems/export")
    def export(ids: list[str], user=User, c=DB):
        require(0 < len(ids) <= 5000, "Выберите от 1 до 5000 систем", 422)
        rows = c.execute(
            f"select data from {visible(user, 'systems')} where id=any(%s) order by id",
            (ids,),
        ).fetchall()
        require(len(rows) == len(set(ids)), "Состав доступных систем изменился", 409)
        out = io.StringIO()
        writer = csv.writer(out)
        keys = columns["systems"].split()
        writer.writerow(keys)
        for row in rows:
            values = [row["data"].get(key, "") for key in keys]
            writer.writerow(
                [
                    "'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v
                    for v in values
                ]
            )
        return Response(
            out.getvalue().encode("utf-8-sig"),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=systems.csv"},
        )

    @api.get("/fields/{id}")
    def detail(id: str, user=User, c=DB):
        row = c.execute(
            f"""select p.data as field,f.data as flow,s.data as master from {visible(user, "fields")} p
        join {visible(user, "flows")} f on p.flow=f.id join {visible(user, "systems")} s on s.id=p.master where p.id=%s""",
            (id,),
        ).fetchone()
        require(row, "Поле не найдено", 404)
        row["comments"] = (
            c.execute(
                "select action,actor,created,detail from events where action='comment' and detail->>'field'=%s order by id desc limit 100",
                (id,),
            ).fetchall()
            if user in roles[1:5]
            else []
        )
        return row

    @api.get("/interactions")
    def interactions(cursor: str = "", user=User, c=DB):
        return c.execute(
            f"""select data->>'interaction_id' id,min(data->>'interaction_name') name,count(*) flows
            from {visible(user, "flows")} where data->>'interaction_id'>%s group by 1 order by 1 limit 100""",
            (cursor,),
        ).fetchall()

    @api.get("/interactions/{id}")
    def interaction(id: str, user=User, c=DB):
        row = c.execute(
            f"select id from {visible(user, 'flows')} where data->>'interaction_id'=%s order by id limit 1",
            (id,),
        ).fetchone()
        require(row, "Обмен не найден", 404)
        return row

    @api.get("/changes/{id}")
    def change(id: int, user=User, c=DB):
        require(user in roles[1:5])
        row = c.execute("select * from changes where id=%s", (id,)).fetchone()
        require(row, "Проект не найден", 404)
        return row
