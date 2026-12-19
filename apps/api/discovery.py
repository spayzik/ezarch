import json
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

import yaml
from fastapi import HTTPException

from .core import Jsonb, draft, event, require, who


def digest(d):
    return sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()


def normalize(c, kind, d):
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
    elif kind == "routes":
        for r in d["routes"]:
            f = c.execute(
                "select data from flows where id=%s and data->>'environment'=%s",
                (r.get("flow"), d["environment"]),
            ).fetchone()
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
                    "select data from fields where flow=%s order by id", (r["flow"],)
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
                        "flow": r["flow"],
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
    count = 0
    for item in normalize(c, kind, d):
        c.execute(
            "insert into proposals(fingerprint,source,observed,evidence) values(%s,%s,%s,%s) on conflict do nothing",
            (digest([source, item]), source, when, Jsonb(item)),
        )
        count += c.rowcount
    return count


def register(api, User, DB):
    @api.get("/review")
    def queue(user=User, c=DB):
        require(user in ("analyst", "architect"))
        return {
            "rows": c.execute("select * from proposals order by id").fetchall(),
            "sources": c.execute("select * from sources").fetchall(),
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
        note: str = "",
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
        if action == "draft" and "survey" in item:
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
