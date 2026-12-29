"""Scoped projections for a single selected exchange and point in time."""

from datetime import datetime
from typing import Literal

from fastapi import Query

from .core import field_roles, require, roles, visible
from .expenses import breakdown
from .initiatives import finance_actor, finance_snapshot


def published(c, kind, ids, revision):
    return [
        r["data"]
        for r in c.execute(
            """
        select distinct on (item->1->>'external_id') item->1 as data
        from changes ch cross join lateral jsonb_array_elements(ch.body) item
        where ch.status='published' and ch.rev<=%s and item->>0=%s
          and item->1->>'external_id'=any(%s)
          and not exists (
            select 1 from changes undo where undo.status='published'
            and undo.rev>ch.rev and undo.rev<=%s
            and (undo.registry_action->'withdrawn') ? (%s::text || ':' || (item->1->>'external_id')))
        order by item->1->>'external_id',ch.rev desc""",
            (revision, kind, ids, revision, kind),
        )
    ]


def context(c, user, flow, environment, revision, at, layer, period, field):
    require(
        layer in {"architecture"}
        or (layer == "signals" and user in ("analyst", "architect"))
        or (layer == "state" and user in ("architect", "ops"))
        or (layer == "costs" and user in ("finance", "director"))
        or (layer == "changes" and user in roles[1:8])
    )
    require(not field or user in field_roles)
    require(not at or at.tzinfo, "Укажите часовой пояс", 422)
    if layer == "costs":
        finance_actor(c, user)
    org = c.execute("select rev from org for share").fetchone()
    if layer == "costs":
        finance_snapshot(c)
    require(
        org and (revision is None or 0 < revision <= org["rev"]),
        "Версия не найдена",
        404,
    )
    current = c.execute(
        f"select data from {visible(user, 'flows')} where id=%s", (flow,)
    ).fetchone()
    require(current, "Поток недоступен", 404)
    archive = at is not None or (revision is not None and revision != org["rev"])
    require(
        not archive or user not in ("sales_reader", "auditor"), "Архив недоступен", 403
    )
    result = {
        "layer": layer,
        "environment": environment,
        "revision": revision or org["rev"],
        "at": at,
        "historical": archive,
        "period": period,
        "items": [],
        "truncated": False,
    }
    selected = current["data"]
    if archive:
        row = c.execute(
            """select rev,published_at from changes where status='published' and rev<=%s
           and (%s::timestamptz is null or published_at<=%s) order by rev desc limit 1""",
            (revision or org["rev"], at, at),
        ).fetchone()
        if not row or (revision and row["rev"] != revision):
            return {**result, "gap": "Нет данных за это время для выбранной версии"}
        revision = row["rev"]
        at = at or row["published_at"]
        result.update(at=at, revision=revision)
        found = published(c, "flows", [flow], revision)
        if not found or found[0]["environment"] != environment:
            return {**result, "gap": "Нет снимка потока в этой среде"}
        selected = found[0]
    require(
        selected.get("environment") == environment,
        "Поток недоступен в выбранной среде",
        404,
    )
    ids = list(dict.fromkeys([selected["sender"], selected["receiver"]]))
    systems = (
        published(c, "systems", ids, revision)
        if archive
        else [
            x["data"]
            for x in c.execute(
                f"select data from {visible(user, 'systems')} where id=any(%s)", (ids,)
            )
        ]
    )
    if len(systems) != len(ids):
        return {**result, "gap": "Снимок сторон обмена недоступен"}
    result.update(
        flow=selected,
        systems=[
            {k: s.get(k) for k in ("external_id", "domain", "name", "owner_group")}
            for s in systems
        ],
    )
    if user in field_roles:
        view = "scoped_contracts" if user == "auditor" else "contract_versions"
        snapshot = c.execute(
            f"select version,revision,fields from {view} where flow=%s and revision<=%s order by revision desc limit 1",
            (flow, result["revision"]),
        ).fetchone()
        result["contract"] = snapshot
        if field:
            require(
                snapshot
                and any(f["external_id"] == field for f in (snapshot["fields"] or [])),
                "Поле недоступно",
                404,
            )
    if layer == "signals":
        result["items"] = c.execute(
            """select source,external_id,calls,observed,loaded,fingerprint from call_samples
          where environment=%s and (%s::timestamptz is null or observed<=%s and loaded<=%s)
          and sender=%s and receiver=%s order by observed desc,loaded desc,fingerprint limit 26""",
            (environment, at, at, at, selected["sender"], selected["receiver"]),
        ).fetchall()
        result["note"] = (
            "Агрегаты по точным идентификаторам сторон. Они не доказывают конкретный поток и состав его полей."
        )
    elif layer == "state":
        result["items"] = c.execute(
            """select i.id,i.instance,i.occurred,i.fact,i.classification,e.source,e.up,e.revision,
               x.system,coalesce((e.snapshot->'instance'->>'ttl')::int,x.ttl) ttl
           from incident i join instances x on (x.id,x.environment)=(i.instance,i.environment)
           left join incident_evidence e on e.event_id=i.id
           where i.environment=%s and x.system=any(%s)
           and (%s::timestamptz is null or (i.occurred<=%s and e.recorded<=%s and e.revision<=%s))
           order by i.occurred desc,i.id desc limit 26""",
            (environment, ids, at, at, at, result["revision"]),
        ).fetchall()
        result["note"] = (
            "События экземпляров обеих систем. Совпадение по времени не устанавливает причину."
        )
    elif layer == "costs":
        if archive:
            return {
                **result,
                "gap": "Нет финансового снимка на эту дату. Текущие суммы не подставлены.",
            }
        for kind in ("plan", "actual"):
            for row in breakdown(c, period, kind, "", user=user)["rows"]:
                if row["id"] in ids:
                    result["items"].append(
                        {
                            "kind": kind,
                            "system": row["id"],
                            "value": row["exact_amount"],
                            "covered": row["has_baseline"],
                        }
                    )
        result["note"] = (
            "Суммы по системам за год, без распределения по средам и потокам."
        )
    elif layer == "changes":
        result["items"] = c.execute(
            """select id,rev,published_at from changes ch
         where status='published' and rev<=%s and exists(select from jsonb_array_elements(ch.body) item
           where (item->>0='flows' and item->1->>'external_id'=%s)
             or (%s and item->>0='fields' and item->1->>'flow_id'=%s))
         order by rev desc limit 26""",
            (result["revision"], flow, user in roles[1:5], flow),
        ).fetchall()
    if layer != "architecture" and not result["items"]:
        result["gap"] = (
            "В журнале обеих систем нет событий"
            if layer == "state"
            else "По выбранным условиям нет данных"
        )
    if len(result["items"]) > 25:
        result.update(truncated=True, items=result["items"][:25])
    return result


def register(api, User, DB):
    @api.get("/graph/context")
    def layer_context(
        flow: str,
        environment: str,
        layer: Literal[
            "architecture", "signals", "state", "costs", "changes"
        ] = "architecture",
        revision: int | None = None,
        at: datetime | None = None,
        period: int = Query(2026, ge=2000, le=2100),
        field: str = "",
        user=User,
        c=DB,
    ):
        return context(c, user, flow, environment, revision, at, layer, period, field)
