from copy import deepcopy
from typing import Literal

from fastapi import Header
from pydantic import BaseModel, ConfigDict, Field

from .contracts import validate_versions
from .core import Jsonb, columns, event, require, roles, tables, validate, who


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    base: int
    reason: str = Field(min_length=1, max_length=512)
    edits: dict[int, dict[str, str]] = Field(default_factory=dict)
    resolutions: dict[int, dict[str, Literal["current", "proposed"]]] = Field(
        default_factory=dict
    )


def snapshot(c, body):
    lookup = {}
    for k in tables:
        ids = [d["external_id"] for t, d in body if t == k]
        if ids:
            lookup.update(
                {
                    (k, r["id"]): r["data"]
                    for r in c.execute(
                        f"select id,data from {k} where id=any(%s)", (ids,)
                    )
                }
            )
    return [lookup.get((k, d["external_id"])) for k, d in body]


def compare(row, current):
    differences = []
    for i, (_, proposed) in enumerate(row["body"]):
        old = (row["baseline"] or current)[i] or {}
        live = current[i] or {}
        for key in sorted(old.keys() | live.keys() | proposed.keys()):
            if old.get(key) == live.get(key) == proposed.get(key):
                continue
            differences.append(
                {
                    "index": i,
                    "field": key,
                    "original": old.get(key),
                    "current": live.get(key),
                    "proposed": proposed.get(key),
                    "conflict": old.get(key) != live.get(key)
                    and old.get(key) != proposed.get(key)
                    and live.get(key) != proposed.get(key),
                }
            )
    return differences


def register(api, User, DB):
    @api.get("/changes/{id}/comparison")
    def comparison(id: int, user=User, c=DB):
        require(user in roles[1:5])
        org = c.execute("select rev from org for share").fetchone()
        row = c.execute("select * from changes where id=%s", (id,)).fetchone()
        require(row, "Проект не найден", 404)
        live = snapshot(c, row["body"])
        return {
            "registry_action": row.get("registry_action"),
            "edit": row["edit_no"],
            "base": row["base"],
            "revision": org["rev"],
            "diff": compare(row, live),
            "editable": [
                [
                    key
                    for key in d
                    if key in columns.get(k, "").split() and key != "external_id"
                ]
                for k, d in row["body"]
            ],
            "history": c.execute(
                "select edit_no,actor,reason,status,created,prior_votes from change_history where change_id=%s order by edit_no desc",
                (id,),
            ).fetchall(),
        }

    @api.put("/changes/{id}")
    def revise(id: int, data: Revision, if_match: str = Header(), user=User, c=DB):
        require(user == "analyst")
        row = c.execute(
            "select * from changes where id=%s for update", (id,)
        ).fetchone()
        require(row and row["author"] == who(user))
        require(
            not row.get("registry_action"),
            "Для операции реестра нужен новый предпросмотр",
            409,
        )
        require(
            row["status"] in ("draft", "in_review", "approved"),
            "Проект уже завершён",
            409,
        )
        require(
            if_match == f'"{row["edit_no"]}"',
            "Проект изменился, откройте сравнение заново",
            412,
        )
        require(
            c.execute(
                "select 1 from org where rev=%s for update", (data.base,)
            ).fetchone(),
            "Версия реестра изменилась",
            412,
        )
        if data.base != row["base"]:
            require(
                row["baseline"] is not None and not row["removed_fields"],
                "Создайте проект на основе последней версии",
                409,
            )
        body = deepcopy(row["body"])
        live = snapshot(c, body)
        for i, fields in data.edits.items():
            require(0 <= i < len(body), "Неверный номер записи", 422)
            k, d = body[i]
            require(
                set(fields) <= set(columns.get(k, "").split()) - {"external_id"},
                "Нельзя менять ключ",
                422,
            )
            d.update(fields)
        for diff in compare({**row, "body": body}, live):
            i, field = diff["index"], diff["field"]
            choice = data.resolutions.get(i, {}).get(field)
            require(not diff["conflict"] or choice, "Разрешите конфликт: " + field, 409)
            if choice == "current" or diff["original"] == diff["proposed"]:
                if diff["current"] is None:
                    body[i][1].pop(field, None)
                else:
                    body[i][1][field] = diff["current"]
        for i, (k, d) in enumerate(body):
            if k == "aliases":
                require(not live[i] or live[i] == d, "Повторите сверку алиаса", 409)
            if (
                k in ("systems", "fields")
                and row["baseline"]
                and row["baseline"][i]
                and not live[i]
            ):
                require(False, "Запись больше не существует", 409)
        diff = validate(c, body)
        validate_versions(c, diff)
        require(diff or row["removed_fields"], "Изменения уже учтены", 409)
        require(
            body != row["body"] or data.base != row["base"] or row["status"] != "draft",
            "Нет изменений",
            422,
        )
        c.execute(
            """insert into change_history(change_id,edit_no,actor,base,status,prior_body,prior_votes,prior_digest,reason)
          values(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                id,
                row["edit_no"],
                who(user),
                row["base"],
                row["status"],
                Jsonb(row["body"]),
                row["votes"],
                row["signed_digest"],
                data.reason,
            ),
        )
        c.execute("delete from signatures where change_id=%s", (id,))
        result = c.execute(
            """update changes set body=%s,baseline=%s,base=%s,status='draft',votes='{}',signed_digest=null,
           edit_no=edit_no+1 where id=%s returning id,edit_no""",
            (Jsonb(body), Jsonb(live), data.base, id),
        ).fetchone()
        event(c, user, "revise", result)
        return result
