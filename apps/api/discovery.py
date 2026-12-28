import json
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal

import yaml
from fastapi import Body, HTTPException, Query

from .core import Jsonb, draft, event, require, who


def digest(d):
    return sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()


SURVEY_KEYS = ("name", "owner", "purpose", "domain", "source", "peer", "external_id")
ROUTE_KEYS = (
    "flow",
    "version",
    "sender",
    "receiver",
    "receiver_alias",
    "label",
    "state",
    "method",
    "path",
    "transport",
)


def project_record(row, keys):
    """Keep scalar inventory data only, never raw request/response messages."""
    require(isinstance(row, dict), "Проверьте структуру записи", 422)
    result = {k: row[k] for k in keys if k in row}
    require(all(isinstance(v, str) for v in result.values()), "Ожидался текст", 422)
    return result


def route_evidence(raw):
    record = project_record(raw, ROUTE_KEYS)
    if "path" in record:
        record["path"] = record["path"].partition("?")[0]
    if "request" in raw:
        request = raw["request"]
        require(isinstance(request, dict), "Проверьте запрос", 422)
        fields = request.get("schema", [])
        require(isinstance(fields, list), "Проверьте схему запроса", 422)
        record["request"] = {
            "schema": [project_record(x, ("name", "type")) for x in fields]
        }
    if (
        "response" in raw
        and isinstance(raw["response"], dict)
        and "schema" in raw["response"]
    ):
        schema = raw["response"]["schema"]
        require(isinstance(schema, list), "Проверьте схему ответа", 422)
        fields = []
        for item in schema:
            field = project_record(item, ("name", "type"))
            require(
                field.get("name")
                and field.get("type")
                and all(type(item.get(k)) is bool for k in ("required", "nullable")),
                "Неполное описание поля",
                422,
            )
            fields.append(
                {**field, "required": item["required"], "nullable": item["nullable"]}
            )
        record["response"] = {"schema": fields}
    return record


def schema_shape(node):
    # OpenAPI extensions, examples, headers, descriptions and defaults may contain private data.
    if not isinstance(node, dict):
        return {}
    shape = {
        k: node[k]
        for k in ("type", "format", "$ref", "nullable", "operationId")
        if isinstance(node.get(k), (str, bool))
    }
    for key in ("properties", "responses", "content"):
        if isinstance(node.get(key), dict):
            shape[key] = {
                name: schema_shape(value) for name, value in node[key].items()
            }
    for key in ("items", "requestBody", "schema"):
        if isinstance(node.get(key), dict):
            shape[key] = schema_shape(node[key])
    for key in ("oneOf", "allOf", "anyOf"):
        if isinstance(node.get(key), list):
            shape[key] = [schema_shape(item) for item in node[key]]
    if isinstance(node.get("required"), list):
        shape["required"] = [name for name in node["required"] if isinstance(name, str)]
    return shape


def owner_source(name):
    return (
        isinstance(name, str)
        and name.startswith("owner-")
        and name[6:].partition("-")[0].isdecimal()
    )


def route_matches(c, source, environment, route, target):
    if any(
        route.get(key) and route[key] != target[key] for key in ("sender", "receiver")
    ):
        return False
    alias = route.get("receiver_alias")
    if not alias or alias == target["receiver"]:
        return True
    return bool(
        c.execute(
            """select 1 from aliases where source=%s and environment=%s
        and alias=%s and system_id=%s""",
            (source, environment, alias, target["receiver"]),
        ).fetchone()
    )


def normalize(c, kind, d, source):
    if kind == "assistant":
        yield {
            "kind": "Предложение AI-архитектора",
            "title": d["proposal"],
            "fact": f"Версия {d['revision']} · требуется проверка",
        }
    elif kind == "survey":
        require(
            all(
                isinstance(d.get(k), str) and d[k].strip()
                for k in SURVEY_KEYS
                if k != "peer"
            ),
            "Заполните анкету",
            422,
        )
        survey = project_record(d, SURVEY_KEYS)
        survey["peer"] = survey.get("peer", "").strip()
        yield {
            "kind": "Анкета владельца",
            "title": d["name"],
            "fact": d["name"] + " → " + survey["peer"] + " · маршрут не подтверждён"
            if survey["peer"]
            else "Получатель не установлен",
            "survey": survey,
        }
    elif kind == "directory":
        from .directory_feed import apply

        apply(c, d)
    elif kind in ("kubernetes", "github", "gitlab", "kafka", "gateway", "1c", "excel"):
        yield from d["evidence"]
    elif kind == "openapi":
        # Older manual exports were allowed to omit info and responses.
        if (d.get("openapi") or d.get("swagger")) and "info" in d:
            from .feed_formats import specification

            yield from specification(d)
            return
        require(
            '"$ref"' not in json.dumps(d) or all(v.startswith("#/") for v in refs(d)),
            "Внешние ссылки запрещены",
            422,
        )
        for path, methods in d["paths"].items():
            for method in methods:
                if method in (
                    "get",
                    "put",
                    "post",
                    "delete",
                    "patch",
                    "options",
                    "head",
                    "trace",
                ):
                    require(
                        isinstance(path, str)
                        and path.startswith("/")
                        and "?" not in path,
                        "Укажите путь без параметров",
                        422,
                    )
                    yield {
                        "kind": "Контракт",
                        "title": method.upper() + " " + path,
                        "fact": "Клиент не установлен",
                        "schema": schema_shape(methods[method]),
                    }
    elif kind == "calls":
        seen = set()
        for call in d["calls"]:
            key = call["id"]
            count = call["count"]
            require(
                isinstance(key, str)
                and 0 < len(key) <= 100
                and key not in seen
                and type(count) is int
                and 0 < count <= 2**63 - 1,
                "Некорректный агрегат",
                422,
            )
            seen.add(key)
            ends = []
            for side in ("sender", "receiver"):
                name = call[side]
                require(
                    isinstance(name, str) and 0 < len(name) <= 128,
                    "Не указан участник",
                    422,
                )
                match = c.execute(
                    """select id,'ID' reason from systems where id=%s and data->>'lifecycle' is distinct from 'archived'
                    union all select a.system_id,'алиас' from aliases a join systems s on s.id=a.system_id
                     where a.source=%s and a.environment=%s and a.alias=%s and s.data->>'lifecycle' is distinct from 'archived' """,
                    (name, source, d["environment"], name),
                ).fetchall()
                ends.append(
                    match[0]
                    if len({r["id"] for r in match}) == 1
                    else {"id": name, "reason": "требуется проверка"}
                )
            c.execute(
                """insert into call_samples(source,environment,external_id,observed,fingerprint,sender,receiver,calls)
              values(%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing""",
                (
                    source,
                    d["environment"],
                    key,
                    d["observed_at"],
                    digest(
                        {
                            key: call[key]
                            for key in ("sender", "receiver", "id", "count")
                        }
                    ),
                    call["sender"],
                    call["receiver"],
                    count,
                ),
            )
            yield {
                "kind": "Наблюдение вызова",
                "title": key,
                "fact": " → ".join(f"{e['id']} ({e['reason']})" for e in ends)
                + " · состав полей неизвестен",
                "participants": ends,
            }
    elif kind == "routes":
        for raw in d["routes"]:
            r = route_evidence(raw)
            external = r.get("flow")
            linked = c.execute(
                "select flow from route_links where source=%s and environment=%s and external_id=%s",
                (source, d["environment"], external),
            ).fetchone()
            waiting = (
                not linked
                and external
                and c.execute(
                    "select 1 from proposals where source=%s and environment=%s and evidence->'route'->>'flow'=%s limit 1",
                    (source, d["environment"], external),
                ).fetchone()
            )
            flow = linked["flow"] if linked else external
            f = (
                None
                if waiting
                else c.execute(
                    "select data from flows where id=%s and data->>'environment'=%s",
                    (flow, d["environment"]),
                ).fetchone()
            )
            if f and (
                "response" not in r
                or f["data"].get("role") != "response"
                or not route_matches(c, source, d["environment"], r, f["data"])
            ):
                f = None
            if not f:
                yield {
                    "kind": "Новая связь",
                    "title": r.get("label") or r["flow"],
                    "fact": r.get("sender", "?")
                    + " → "
                    + r.get("receiver_alias", "Не сопоставлено"),
                    "route": r,
                }
                continue
            current = [
                x["data"]
                for x in c.execute(
                    "select data from fields where flow=%s order by id", (flow,)
                )
            ]
            for item in r["response"]["schema"]:
                if not any(x["path"] == item["name"] for x in current):
                    yield {
                        "kind": "Контракт",
                        "title": f["data"]["interaction_name"],
                        "fact": f["data"]["interaction_id"]
                        + " / "
                        + f["data"]["local_code"],
                        "flow": flow,
                        "before": [x["path"] for x in current],
                        "new": item,
                    }
        for raw in d.get("aliases", []):
            a = project_record(raw, ("label", "candidate", "possible_system"))
            yield {
                "kind": "Возможный дубль",
                "title": a["label"],
                "fact": a["possible_system"] + " / " + a["candidate"],
                "alias": a,
            }
    else:
        raise HTTPException(422, "Неизвестный адаптер")


def refs(d):
    if isinstance(d, dict):
        for k, v in d.items():
            if k == "$ref":
                yield v
            else:
                yield from refs(v)
    if isinstance(d, list):
        for v in d:
            yield from refs(v)


def sync(c, kind, d, *, reject_older=False):
    require(len(json.dumps(d)) < 500000, "Превышен размер", 413)
    name = d.get("source", "local")
    require(
        isinstance(name, str) and name.strip() and "/" not in name,
        "Проверьте код источника",
        422,
    )
    source = kind + "/" + name
    env = d.get("environment") if kind != "assistant" else None
    if kind in ("routes", "calls") or env is not None:
        require(env in ("TEST", "PROD", "DEV"), "Укажите окружение", 422)
        if env != "PROD":
            source += "/" + env
    when = (
        datetime.fromisoformat(d["observed_at"])
        if "observed_at" in d
        else datetime.now(UTC)
    )
    require(when.tzinfo, "Укажите часовой пояс", 422)
    if not c.execute(
        """insert into sources values(%s,%s,%s,now()) on conflict(name) do update set
 checkpoint=excluded.checkpoint,observed=excluded.observed,synced=now() where sources.observed<=excluded.observed returning name""",
        (source, digest(d), when),
    ).fetchone():
        require(not reject_older, "Снимок старше последнего успешного", 409)
        return 0
    count = store(c, kind, d, source, env, when)
    from .attestation import reconcile

    reconcile(c)
    return count


def store(c, kind, d, source, env, when):
    count = 0
    for item in normalize(c, kind, d, source):
        fingerprint = digest(
            [source, item] if env in (None, "PROD") else [source, env, item]
        )
        candidate = item.get("alias", {}).get("candidate") or item.get("route", {}).get(
            "receiver_alias"
        )
        if candidate:
            matched = c.execute(
                "select system_id from aliases where source=%s and environment=%s and alias=%s",
                (source, env, candidate),
            ).fetchone()
            if (
                matched
                and "alias" in item
                and item["alias"]["possible_system"] == matched["system_id"]
            ):
                continue
            if matched and "route" in item:
                item["confirmed_receiver"] = matched["system_id"]
                # A published alias is a new basis for manual matching. Keep the
                # original decision linked to the alias change, never reopen it.
                if item["route"].get("flow") and item["route"].get("response"):
                    fingerprint = digest([source, env, item])
        c.execute(
            """insert into proposals(fingerprint,source,observed,evidence,environment)
                   values(%s,%s,%s,%s,%s) on conflict do nothing""",
            (fingerprint, source, when, Jsonb(item), env),
        )
        count += c.rowcount
        if not c.rowcount and kind in ("calls", "survey", "openapi", "routes"):
            c.execute(
                """update proposals set observed=greatest(observed,%s),environment=coalesce(environment,%s)
                where fingerprint=%s and (observed<%s or environment is null and %s::text is not null)""",
                (when, env, fingerprint, when, env),
            )
    return count


def review_rows(c):
    rows = c.execute("""select p.*,c.status as project_status from proposals p
                 left join changes c on p.change_id=c.id order by p.id""").fetchall()
    surveys = {}
    for row in rows:
        item = row["evidence"]
        if "survey" in item:
            survey = project_record(item["survey"], SURVEY_KEYS)
            item["survey"] = survey
            surveys.setdefault(survey["external_id"], []).append(row)
        if "schema" in item:
            item["schema"] = schema_shape(item["schema"])
        if "route" in item:
            try:
                item["route"] = route_evidence(item["route"])
            except HTTPException:
                # A malformed legacy route must not disable the entire review queue.
                item["route"] = {}
                item["fact"] = "Нужна повторная выгрузка маршрута"
        if "alias" in item:
            item["alias"] = project_record(
                item["alias"], ("label", "candidate", "possible_system")
            )
        if "new" in item:
            item["new"] = {
                k: v
                for k, v in item["new"].items()
                if k in ("name", "type", "required", "nullable")
                and type(v) in (str, bool)
            }
    if surveys:
        published = {
            r["id"]: {
                "external_id": r["id"],
                "owner_group": r["data"].get("owner_group"),
            }
            for r in c.execute(
                "select id,data from systems where id=any(%s)", (list(surveys),)
            )
        }
        for code, group in surveys.items():
            current = published.get(code)
            claims = [
                {
                    "source": r["source"],
                    "owner": r["evidence"]["survey"]["owner"],
                    "id": r["id"],
                }
                for r in group
                if r["status"] in ("sent", "pending", "draft")
            ]
            owners = {x["owner"] for x in claims}
            conflicting_claims = len(owners) > 1
            if current and current["owner_group"]:
                owners.add(current["owner_group"])
            for row in group:
                row.update(
                    conflicting_claims=conflicting_claims,
                    owner_conflict=len(owners) > 1,
                    published=current,
                    claims=claims[:10],
                    claim_count=len(claims),
                )
    return rows


def relation_page(c, environment, state, offset, limit):
    """Report directed pairs. A call never proves a field or a specific flow.

    Do not use the stored ID on a proposal as authority. Resolve raw service
    names again against active systems and source-scoped aliases on every read.
    """
    rows = c.execute(
        """
        with active as (
            select id, data->>'owner_group' owner from systems
            where data->>'lifecycle' is distinct from 'archived'
        ), registered as (
            select sender, receiver, count(*) as flows, min(id) as flow
            from flows where data->>'environment'=%(env)s
            group by sender,receiver
        ), ranked as (
            select *, dense_rank() over(
                partition by source,external_id order by observed desc
            ) as position
            from call_samples where environment=%(env)s
        ), latest as (
            select source,external_id,observed,min(sender) sender,min(receiver) receiver,
                   count(distinct (sender,receiver))<>1 ambiguous
            from ranked where position=1 group by source,external_id,observed
        ), raw as (
            select p.id,p.source,p.observed,
                case when p.evidence ? 'participants' then 'call'
                     when p.evidence ? 'route' then 'route'
                     else 'spec' end as kind,
                coalesce(s.sender,p.evidence#>>'{route,sender}',p.evidence#>>'{parties,x-sender}') sender,
                coalesce(s.receiver,p.evidence#>>'{route,receiver}',p.evidence#>>'{route,receiver_alias}',
                         p.evidence#>>'{parties,x-receiver}') receiver,
                s.ambiguous
            from proposals p
            left join latest s on p.evidence ? 'participants'
                and (s.source,s.external_id,s.observed)=(p.source,p.evidence->>'title',p.observed)
            where p.environment=%(env)s and p.status<>'reject'
            and (s.external_id is not null or p.evidence ? 'route' or p.evidence ? 'parties')
        ), resolved as (
            select r.id,r.source,r.observed,r.kind,r.ambiguous,
                coalesce(l.id,a.system_id,r.sender,'') sender,
                coalesce(t.id,b.system_id,r.receiver,'') receiver
            from raw r
            left join active l on r.sender=l.id
            left join active t on r.receiver=t.id
            left join aliases a on a.source=r.source and a.environment=%(env)s and a.alias=r.sender
            left join aliases b on b.source=r.source and b.environment=%(env)s and b.alias=r.receiver
        ), evidence as (
            select r.*,
                case when ambiguous or l.id is null or t.id is null or r.sender=r.receiver
                     then 'unresolved'
                     when kind='spec' then 'declared'
                     when observed is null or observed not between now()-interval '24 hours' and now()
                     then 'stale'
                     when kind='call' then 'observed'
                     else 'configured' end as state
            from resolved r
            left join active l on r.sender=l.id
            left join active t on r.receiver=t.id
        ), chosen as (
            select distinct on (sender,receiver) *
            from evidence where state<>'unresolved'
            order by sender,receiver,
                case state when 'observed' then 1 when 'configured' then 2 when 'declared' then 3 else 4 end,
                observed desc,id desc
        ), pairs as (
            select coalesce(g.sender,e.sender) sender,coalesce(g.receiver,e.receiver) receiver,
                   coalesce(g.flows,0) flows,g.flow,coalesce(e.state,'missing') state,
                   e.source,e.observed,e.id proposal
            from registered g full join chosen e using(sender,receiver)
            union all
            select sender,receiver,0,null,state,source,observed,id
            from evidence where state='unresolved'
        )
        select p.*, l.owner, f.data->>'interaction_id' interaction,
               case when p.observed<=now() then floor(extract(epoch from now()-p.observed)/3600) end age_hours
        from pairs p
        left join active l on p.sender=l.id
        left join flows f on p.flow=f.id
        where (%(state)s='all' or p.state=%(state)s)
        order by p.sender,p.receiver,p.proposal nulls last limit %(size)s offset %(offset)s
        """,
        {"env": environment, "state": state, "size": limit + 1, "offset": offset},
    ).fetchall()
    return {"environment": environment, "rows": rows[:limit], "more": len(rows) > limit}


def register(api, User, DB):
    @api.post("/review/{id}/match")
    def match(id: int, flow: str, user=User, c=DB):
        require(user == "architect")
        row = c.execute(
            "select * from proposals where id=%s and status in ('pending','sent') for update",
            (id,),
        ).fetchone()
        require(row, "Заявка не найдена", 404)
        route = row["evidence"].get("route", {})
        external = route.get("flow")
        env = row["environment"]
        require(
            external and route.get("response", {}).get("schema"),
            "Нет схемы ответа",
            422,
        )
        target = c.execute(
            "select sender,receiver from flows where id=%s and data->>'environment'=%s and data->>'role'='response' for share",
            (flow, env),
        ).fetchone()
        require(
            target and route_matches(c, row["source"], env, route, target),
            "Проверьте код ответа, участников и окружение",
            422,
        )
        c.execute(
            "insert into route_links(source,environment,external_id,flow,actor,proposal) values(%s,%s,%s,%s,%s,%s) on conflict do nothing",
            (row["source"], env, external, flow, who(user), id),
        )
        require(c.rowcount, "Маршрут уже сопоставлен", 409)
        count = store(
            c,
            "routes",
            {"environment": env, "routes": [route]},
            row["source"],
            env,
            row["observed"],
        )
        c.execute(
            "update proposals set status='matched',actor=%s,note=%s where id=%s",
            (who(user), "Подтверждённый поток · " + flow, id),
        )
        event(c, user, "match_route", {"id": id, "flow": flow})
        return {"created": count}

    @api.get("/review/relations")
    def relations(
        environment: Literal["PROD", "TEST", "DEV"],
        state: Literal[
            "all",
            "observed",
            "configured",
            "declared",
            "stale",
            "missing",
            "unresolved",
        ] = "all",
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=50, ge=1, le=200),
        user=User,
        c=DB,
    ):
        from .identity import lock_current_role

        require(user in ("analyst", "architect"))
        lock_current_role(c, user)
        return relation_page(c, environment, state, offset, limit)

    @api.get("/review")
    def queue(user=User, c=DB):
        require(user in ("analyst", "architect"))
        return {
            "rows": review_rows(c),
            "sources": c.execute(
                "select * from sources where name not like 'directory/%%'"
            ).fetchall(),
            "aliases": c.execute(
                "select source,environment,alias,system_id from aliases order by alias"
            ).fetchall(),
        }

    @api.get("/directory")
    def directory_status(user=User, c=DB):
        require(user == "security")
        from .directory_feed import list_directories

        return list_directories(c)

    @api.post("/sources/{kind}")
    def ingest(kind: str, data: dict, preview: bool = False, user=User, c=DB):
        require(user == ("security" if kind == "directory" else "analyst"))
        require(kind in ("directory", "openapi", "routes", "survey"))
        if kind == "survey":
            require(
                not owner_source(data.get("source")),
                "Ответьте через назначенную анкету",
                403,
            )
        if kind == "openapi" and "yaml" in data:
            try:
                raw = data["yaml"]
                require(
                    isinstance(raw, str) and len(raw) <= 500000, "Превышен размер", 413
                )
                for token in yaml.scan(raw):
                    require(
                        not isinstance(
                            token,
                            (
                                yaml.tokens.AliasToken,
                                yaml.tokens.AnchorToken,
                                yaml.tokens.TagToken,
                            ),
                        ),
                        "YAML со ссылками или тегами не поддерживается",
                        422,
                    )
                data = yaml.safe_load(raw)
                require(isinstance(data, dict), "Нужен документ OpenAPI", 422)
            except (yaml.YAMLError, RecursionError) as e:
                raise HTTPException(422, "Проверьте YAML") from e
        try:
            if kind == "directory":
                from .directory_feed import apply
                from .directory_feed import normalize as parse_directory

                data = parse_directory(data)
                if preview:
                    return apply(c, data, preview=True)
            require(not preview, "Используйте предпросмотр файлового источника", 422)
            return sync(c, kind, data)
        except (TypeError, KeyError, ValueError, AttributeError, RecursionError) as e:
            raise HTTPException(422, "Проверьте структуру выгрузки") from e

    @api.post("/review/{id}")
    def decide(
        id: int,
        action: str,
        note: str = Body(default="", embed=True, max_length=1000),
        target: str = "",
        participant: Literal["", "sender", "receiver"] = "",
        master: str = "",
        version: str = "",
        user=User,
        c=DB,
    ):
        require(user == "analyst")
        row = c.execute(
            "select * from proposals where id=%s for update", (id,)
        ).fetchone()
        require(row and row["status"] in ("pending", "sent"), "Уже обработано", 409)
        require(
            action in ("reject", "sent", "draft", "owner")
            and (action not in ("reject", "owner") or note.strip()),
            "Нужна причина",
            422,
        )
        item = row["evidence"]
        change = None
        if action == "draft" and "confirmed_receiver" in item:
            require(False, "Привязка уже существует", 409)
        if action in ("draft", "owner") and "survey" in item:
            survey = item["survey"]
            require(
                not c.execute(
                    """select 1 from proposals where id<>%s and status in ('pending','sent','draft')
              and evidence->'survey'->>'external_id'=%s and evidence->'survey'->>'owner'<>%s""",
                    (id, survey["external_id"], survey["owner"]),
                ).fetchone(),
                "Сначала разрешите конфликт между анкетами",
                409,
            )
        if action == "owner":
            require("survey" in item, "Выберите анкету", 422)
            survey = item["survey"]
            rev = c.execute("select rev from org for update").fetchone()["rev"]
            current = c.execute(
                "select data from systems where id=%s and data->>'lifecycle' is distinct from 'archived'",
                (survey["external_id"],),
            ).fetchone()
            require(current, "Карточка недоступна", 409)
            system = {**current["data"], "owner_group": survey["owner"]}
            change = draft(c, user, [["systems", system]], rev).get("id")
            require(change, "Владелец уже назначен", 409)
            action = "draft"
        elif action == "draft" and (
            "alias" in item or "route" in item or "participants" in item
        ):
            alias = item.get("alias", {}).get("candidate") or item.get("route", {}).get(
                "receiver_alias"
            )
            if "participants" in item:
                require(participant, "Укажите сторону вызова", 422)
                end = item["participants"][0 if participant == "sender" else 1]
                require(
                    end["reason"] == "требуется проверка", "Участник уже определён", 409
                )
                alias = end["id"]
            require(
                isinstance(alias, str)
                and alias.strip()
                and len(alias) <= 200
                and row["environment"]
                and target,
                "Укажите получателя и повторите сверку при отсутствии окружения",
                422,
            )
            require(
                c.execute(
                    "select 1 from systems where id=%s and data->>'lifecycle' is distinct from 'archived'",
                    (target,),
                ).fetchone(),
                "Выберите активную систему",
                422,
            )
            require(
                not c.execute(
                    "select 1 from aliases where source=%s and environment=%s and alias=%s",
                    (row["source"], row["environment"], alias),
                ).fetchone(),
                "Алиас уже опубликован, обновите источник",
                409,
            )
            data = {
                "external_id": digest([row["source"], row["environment"], alias]),
                "system_id": target,
                "alias": alias,
                "source": row["source"],
                "environment": row["environment"],
            }
            change = draft(
                c,
                user,
                [["aliases", data]],
                c.execute("select rev from org").fetchone()["rev"],
            ).get("id")
            require(change, "Привязка уже существует", 409)
        elif action == "draft" and "survey" in item:
            d = item["survey"]
            system = {k: d[k] for k in ("name", "purpose", "domain", "external_id")}
            system["owner_group"] = d["owner"]
            require(
                not c.execute(
                    "select 1 from systems where id=%s", (system["external_id"],)
                ).fetchone(),
                "Система уже есть",
                409,
            )
            change = draft(
                c,
                user,
                [["systems", system]],
                c.execute("select rev from org").fetchone()["rev"],
            )["id"]
        elif action == "draft":
            require(
                "new" in item and master and version, "Проверьте мастер и версию", 422
            )
            new = item["new"]
            field = {
                "external_id": item["flow"] + "." + new["name"],
                "flow_id": item["flow"],
                "contract_version": version,
                "path": new["name"],
                "type": new["type"],
                "required": str(new["required"]).lower(),
                "nullable": str(new["nullable"]).lower(),
                "master_id": master,
            }
            change = draft(
                c,
                user,
                [["fields", field]],
                c.execute("select rev from org").fetchone()["rev"],
            ).get("id")
            require(change, "Нет изменений", 409)
        c.execute(
            "update proposals set status=%s,note=%s,actor=%s,change_id=%s where id=%s",
            (action, note, who(user), change, id),
        )
        event(c, user, action, id)
        return change
