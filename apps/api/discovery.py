import json
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

import yaml
from fastapi import Body, HTTPException

from .core import Jsonb, draft, event, require, who


def digest(d):
    return sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()


def normalize(c, kind, d, source):
    if kind == "assistant":
        yield {
            "kind": "Предложение AI-архитектора",
            "title": d["proposal"],
            "fact": f"Ревизия {d['revision']} · требуется проверка",
        }
    elif kind == "survey":
        require(
            all(
                isinstance(d.get(k), str) and d[k].strip()
                for k in (
                    "name",
                    "owner",
                    "purpose",
                    "domain",
                    "source",
                    "peer",
                    "external_id",
                )
            ),
            "Заполните анкету",
            422,
        )
        yield {
            "kind": "Анкета владельца",
            "title": d["name"],
            "fact": d["name"] + " → " + d["peer"] + " · маршрут не подтверждён",
            "survey": d,
        }
    elif kind == "directory":
        require(
            isinstance(d["source"], str)
            and d["source"].strip()
            and d.get("observed_at")
            and isinstance(d["users"], list),
            "Укажите каталог, дату наблюдения и пользователей",
            422,
        )
        seen = set()
        for u in d["users"]:
            guid = UUID(u["objectGUID"])
            require(
                guid not in seen
                and type(u["enabled"]) is bool
                and isinstance(u["account"], str)
                and u["account"].strip(),
                "Дублирующийся GUID или неверная запись",
                422,
            )
            seen.add(guid)
            c.execute(
                "insert into directory values(%s,%s,%s,%s) on conflict(directory,guid) do update set account=excluded.account,enabled=excluded.enabled",
                (d["source"], guid, u["account"], u["enabled"]),
            )
    elif kind == "openapi":
        require(
            '"$ref"' not in json.dumps(d) or all(v.startswith("#/") for v in refs(d)),
            "Внешние ссылки запрещены",
            422,
        )
        for path, methods in d["paths"].items():
            for method in methods:
                if method in ("get", "put", "post", "delete", "patch"):
                    yield {
                        "kind": "Контракт",
                        "title": method.upper() + " " + path,
                        "fact": "Клиент не установлен",
                        "schema": methods[method],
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
                    """select id,'ID' reason from systems where id=%s
                    union all select system_id,'алиас' from aliases where source=%s and environment=%s and alias=%s""",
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
                    digest(call),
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
        for r in d["routes"]:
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
        for a in d.get("aliases", []):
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


def sync(c, kind, d):
    require(len(json.dumps(d)) < 500000, "Превышен размер", 413)
    source = kind + "/" + d.get("source", "local")
    env = d.get("environment") if kind in ("routes", "calls") else None
    if kind in ("routes", "calls"):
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
        c.execute(
            """insert into proposals(fingerprint,source,observed,evidence,environment)
                   values(%s,%s,%s,%s,%s) on conflict do nothing""",
            (fingerprint, source, when, Jsonb(item), env),
        )
        count += c.rowcount
        if not c.rowcount and kind == "calls":
            c.execute(
                "update proposals set observed=greatest(observed,%s) where fingerprint=%s",
                (when, fingerprint),
            )
        if not c.rowcount and env:
            c.execute(
                "update proposals set environment=%s where fingerprint=%s and environment is null",
                (env, fingerprint),
            )
    return count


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
        require(
            c.execute(
                "select 1 from flows where id=%s and data->>'environment'=%s and data->>'role'='response' for share",
                (flow, env),
            ).fetchone(),
            "Проверьте код ответа и окружение",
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

    @api.get("/review")
    def queue(user=User, c=DB):
        require(user in ("analyst", "architect"))
        return {
            "rows": c.execute("""select p.*,c.status as project_status from proposals p
                 left join changes c on p.change_id=c.id order by p.id""").fetchall(),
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
        return c.execute("""select d.directory,s.synced,s.observed,count(*) as accounts,
         count(*) filter(where not d.enabled) as disabled,count(p.id) as linked
         from directory d left join principals p on p.directory_name=d.directory and p.object_guid=d.guid
         left join sources s on s.name='directory/'||d.directory group by d.directory,s.synced,s.observed
         order by d.directory""").fetchall()

    @api.post("/sources/{kind}")
    def ingest(kind: str, data: dict, user=User, c=DB):
        require(user == ("security" if kind == "directory" else "analyst"))
        require(kind in ("directory", "openapi", "routes", "survey"))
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
            return sync(c, kind, data)
        except (TypeError, KeyError, ValueError, AttributeError) as e:
            raise HTTPException(422, "Проверьте структуру выгрузки") from e

    @api.post("/review/{id}")
    def decide(
        id: int,
        action: str,
        note: str = Body(default="", embed=True, max_length=1000),
        target: str = "",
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
            action in ("reject", "sent", "draft")
            and (action != "reject" or note.strip()),
            "Нужна причина",
            422,
        )
        item = row["evidence"]
        change = None
        if action == "draft" and "confirmed_receiver" in item:
            require(False, "Привязка уже существует", 409)
        if action == "draft" and ("alias" in item or "route" in item):
            alias = item.get("alias", {}).get("candidate") or item.get("route", {}).get(
                "receiver_alias"
            )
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
