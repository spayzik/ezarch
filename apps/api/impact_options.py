"""Selection, scope and context shared by the impact inspector and plan."""

from typing import Annotated

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

from . import processes
from .core import draft, require, roles
from .identity import lock_current_role
from .initiatives import allowed_domains, finance_read
from .map_layers import published


def require_version(c, revision, write=False):
    mode = "update" if write else "share"
    org = c.execute(f"select rev from org for {mode}").fetchone()
    require(
        org and org["rev"] == revision, "Данные изменились. Проверьте их ещё раз", 409
    )


def business(c, user, flows):
    if user not in ("architect", "analyst", "director") or (
        user == "director" and allowed_domains(c, user) is not None
    ):
        return {}
    processes.check_reader(c, user)
    grouped = {}
    for row in c.execute(
        """select id,revision,data from business_processes
         where data->>'status'='Действует' and data->'flows' ?| %s::text[] order by id""",
        (list(flows),),
    ):
        data = row["data"]
        info = {
            key: data.get(key)
            for key in (
                "owner",
                "name",
                "sla",
                "criticality",
                "risks",
                "rto",
                "rpo",
                "documentation",
            )
        }
        info.update(id=row["id"], revision=row["revision"])
        for flow in data["flows"]:
            if flow in flows:
                grouped.setdefault(flow, []).append(info)
    return grouped


def differences(c, old, new, flow):
    # Flow endpoints can change even when no field schema was republished.
    # Resolve the applicable schema at each architecture revision.
    org = c.execute("select rev from org for share").fetchone()
    require(org and new <= org["rev"], "Версия реестра не найдена", 404)
    rows = []
    for rev in (old, new):
        row = c.execute(
            """select revision,fields,mappings from contract_versions
            where flow=%s and revision<=%s order by revision desc limit 1""",
            (flow, rev),
        ).fetchone()
        rows.append(row or {"fields": [], "mappings": []})
    result = []

    def diff(kind, before, after, attrs):
        for key in sorted(before.keys() | after.keys()):
            left = before.get(key, {})
            right = after.get(key, {})
            changes = [k for k in attrs if left.get(k) != right.get(k)]
            if not left or not right or changes:
                result.append(
                    {
                        "kind": kind,
                        "key": key,
                        "subject": (right or left).get("path") or key,
                        "state": "added"
                        if not left
                        else "removed"
                        if not right
                        else "changed",
                        "changes": changes,
                        "before": {k: left.get(k) for k in changes},
                        "after": {k: right.get(k) for k in changes},
                    }
                )

    def fields(row):
        return {r["external_id"]: r for r in row["fields"]}

    def mappings(row):
        return {r["rule"]["external_id"]: r["rule"] for r in row["mappings"]}

    def endpoints(rev):
        return {r["external_id"]: r for r in published(c, "flows", [flow], rev)}

    before, after = endpoints(old), endpoints(new)
    require(before and after, "Версия потока не найдена", 404)
    diff(
        "flow",
        before,
        after,
        ("sender", "receiver", "label", "environment", "role", "reply_to"),
    )
    diff(
        "field",
        fields(rows[0]),
        fields(rows[1]),
        (
            "path",
            "type",
            "required",
            "nullable",
            "master_id",
            "constraints",
            "default_value",
            "dictionary",
        ),
    )
    diff(
        "rule",
        mappings(rows[0]),
        mappings(rows[1]),
        ("source_field", "target_field", "rule"),
    )
    return result


Code = Annotated[str, Field(min_length=1, max_length=256)]


class Transfer(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    system: Code
    replacement: Code
    revision: int = Field(ge=1)
    transfer: list[Code] = Field(min_length=1, max_length=150)
    environment: Code


def register(api, User, DB):
    @api.get("/impact/changes")
    def changes(
        flow: Code, older: int = Query(gt=0), newer: int = Query(gt=0), user=User, c=DB
    ):
        require(user in roles[1:5])
        require(older < newer, "Выберите более раннюю версию", 422)
        return {
            "older": older,
            "newer": newer,
            "differences": differences(c, older, newer, flow),
        }

    @api.get("/impact/options")
    def options(
        revision: int = Query(gt=0),
        system: str = "",
        flow: str = "",
        environment: str = "",
        q: str = "",
        after: str = "",
        user=User,
        c=DB,
    ):
        require(user in (*roles[1:5], "finance", "director"))
        require(system or flow, "Выберите поток или систему", 422)
        require_version(c, revision)
        domains = None
        if user in ("director", "finance"):
            finance_read(c, user)
            domains = allowed_domains(c, user)
        if flow:
            route = c.execute(
                """select f.id,f.data from flows f join systems a on a.id=f.sender join systems b on b.id=f.receiver
                 where f.id=%s and (%s::text[] is null or (a.data->>'domain'=any(%s) and b.data->>'domain'=any(%s)))""",
                (flow, domains, domains, domains),
            ).fetchone()
            require(
                route
                and (not environment or route["data"]["environment"] == environment),
                "Поток не найден",
                404,
            )
            system = route["data"]["sender"]
            environment = route["data"]["environment"]
        item = c.execute(
            """select id,data->>'name' name from systems where id=%s
             and (%s::text[] is null or data->>'domain'=any(%s))""",
            (system, domains, domains),
        ).fetchone()
        require(item, "Система не найдена", 404)
        alternatives = c.execute(
            """select id,data->>'name' name from systems s where id<>%s and
            data->>'lifecycle' is distinct from 'archived' and (%s::text[] is null or data->>'domain'=any(%s))
            and (strpos(lower(concat_ws(' ',id,data->>'name')),lower(%s))>0
                or (%s and exists(select from aliases where system_id=s.id and lower(alias)=lower(%s)
                and (%s='' or environment=%s)))) order by name,id limit 51""",
            (
                system,
                domains,
                domains,
                q.strip(),
                user in roles[1:5],
                q.strip(),
                environment,
                environment,
            ),
        ).fetchall()
        found = c.execute(
            """select f.data from flows f join systems a on a.id=f.sender join systems b on b.id=f.receiver
            where (f.sender=%s or f.receiver=%s) and (%s='' or f.data->>'environment'=%s)
            and (%s::text[] is null or (a.data->>'domain'=any(%s) and b.data->>'domain'=any(%s)))
            and f.id>%s order by f.id limit 151""",
            (
                system,
                system,
                environment,
                environment,
                domains,
                domains,
                domains,
                after,
            ),
        ).fetchall()
        routes = [r["data"] for r in found[:150]]
        process_links = business(c, user, {r["external_id"] for r in routes})
        for r in routes:
            r["process_links"] = process_links.get(r["external_id"], [])
        fields = []
        links = []
        if user in roles[1:5] and flow:
            # One mapping row per published rule. Never derive field lineage from
            # matching names or a shared transport.
            fields = c.execute(
                """select f.data from fields f where f.flow=%s order by f.data->>'path',f.id limit 501""",
                (flow,),
            ).fetchall()
            details = {r["data"]["external_id"]: r["data"] for r in fields[:500]}
            links = c.execute(
                """select l.source,l.target,l.rule from field_links l join flows src on src.id=l.origin
                where l.destination=%s and src.data->>'environment'=%s and l.target->>'external_id'=any(%s)
                order by l.rule->>'external_id' limit 1001""",
                (flow, environment, list(details)),
            ).fetchall()
            for link in links[:1000]:
                details[link["target"]["external_id"]].setdefault("origins", []).append(
                    link
                )
            fields = [r["data"] for r in fields]
        return {
            "flow": flow,
            "system": item,
            "environment": environment,
            "fields": fields[:500],
            "more_fields": len(fields) > 500,
            "more_origins": len(links) > 1000,
            "alternatives": alternatives[:50],
            "more_systems": len(alternatives) > 50,
            "routes": routes,
            "next_after": routes[-1]["external_id"] if len(found) > 150 else None,
        }

    @api.post("/impact/transfer/propose")
    def propose_transfer(data: Transfer, user=User, c=DB):
        require(user == "analyst")
        lock_current_role(c, user)
        require_version(c, data.revision, True)
        require(
            data.system != data.replacement
            and len(data.transfer) == len(set(data.transfer)),
            "Выберите разные системы и потоки",
            422,
        )
        require(
            c.execute(
                """select count(*) n from systems where id=any(%s)
            and data->>'lifecycle' is distinct from 'archived'""",
                ([data.system, data.replacement],),
            ).fetchone()["n"]
            == 2,
            "Проверьте доступность систем",
            409,
        )
        rows = c.execute(
            """select data from flows where id=any(%s) and data->>'environment'=%s
            and (sender=%s or receiver=%s) order by id""",
            (data.transfer, data.environment, data.system, data.system),
        ).fetchall()
        require(len(rows) == len(data.transfer), "Состав потоков изменился", 409)
        body = []
        for row in rows:
            f = row["data"]
            for key in ("sender", "receiver"):
                if f[key] == data.system:
                    f[key] = data.replacement
            require(
                f["sender"] != f["receiver"],
                "Обе стороны совпадут. Согласуйте внутреннюю операцию отдельно.",
                409,
            )
            body.append(["flows", f])
        from .registry_actions import ensure_processes

        ensure_processes(c, body)
        return draft(c, user, body, data.revision)
