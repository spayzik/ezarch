"""A binding is reversible via a signed change, never by editing a past assertion."""

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

from .core import Jsonb, draft, event, require, who


class Reversal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: int = Field(ge=0)
    target: str | None = Field(default=None, min_length=1, max_length=128)
    reason: str = Field(min_length=1, max_length=512)


def key(data):
    return data["source"], data["environment"], data["alias"]


def check(c, data):
    source, env, name = key(data)
    last = c.execute(
        """select * from alias_decisions where source=%s and environment=%s and alias=%s
                     order by id desc limit 1""",
        (source, env, name),
    ).fetchone()
    live = c.execute(
        "select data from aliases where source=%s and environment=%s and alias=%s for update",
        (source, env, name),
    ).fetchone()
    reference = data.get("restore_from")
    action = data.get("operation", "bind")
    if reference is not None:
        require(
            last
            and last["id"] == reference
            and {**last["record"], "system_id": data["system_id"]} == clean(data),
            "Привязка изменилась. Откройте актуальную запись журнала",
            409,
        )
        require(
            action == ("restore" if last["operation"] == "remove" else "remove"),
            "Неверная операция",
            409,
        )
    else:
        require(action == "bind", "Нужна запись журнала", 409)
    if action == "remove":
        require(
            live and live["data"] == clean(data), "Нет такой действующей привязки", 409
        )
    else:
        require(not live, "Имя уже закреплено. Повторите сверку", 409)
        require(
            not c.execute(
                "select 1 from aliases where id=%s", (data["external_id"],)
            ).fetchone(),
            "Занят код привязки",
            409,
        )
        require(
            c.execute(
                "select 1 from systems where id=%s and data->>'lifecycle' is distinct from 'archived'",
                (data["system_id"],),
            ).fetchone(),
            "Нужна активная система",
            409,
        )
        require(
            not c.execute(
                "select 1 from systems where id=%s and id<>%s",
                (name, data["system_id"]),
            ).fetchone(),
            "Имя совпадает с кодом другой системы",
            409,
        )


def clean(data):
    return {
        k: v
        for k, v in data.items()
        if k not in ("operation", "reason", "restore_from")
    }


def publish(c, data, revision, change, user):
    check(c, data)
    record = clean(data)
    if data.get("operation") == "remove":
        c.execute("delete from aliases where id=%s", (data["external_id"],))
    else:
        c.execute(
            "insert into aliases(id,data) values(%s,%s)",
            (data["external_id"], Jsonb(record)),
        )
    c.execute(
        """insert into alias_decisions(source,environment,alias,operation,record,revision,reference,change_id,actor,reason)
          values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            *key(data),
            data.get("operation", "bind"),
            Jsonb(record),
            revision,
            data.get("restore_from"),
            change,
            who(user),
            data.get("reason") or "Согласование привязки",
        ),
    )


def register(api, User, DB):
    @api.get("/alias-decisions")
    def history(before: int | None = Query(None, ge=1), user=User, c=DB):
        require(user in ("analyst", "architect"))
        org = c.execute("select rev from org").fetchone()
        require(org, "Организация не настроена", 409)
        rows = c.execute(
            """select d.*,not exists(select 1 from alias_decisions n
            where (n.source,n.environment,n.alias)=(d.source,d.environment,d.alias) and n.id>d.id) latest,
            p.id proposal,p.observed from alias_decisions d left join lateral
            (select id,observed from proposals where change_id=d.change_id order by id limit 1) p on true
            where %s::bigint is null or d.id<%s order by d.id desc limit 31""",
            (before, before),
        ).fetchall()
        return {"revision": org["rev"], "rows": rows[:30], "more": len(rows) > 30}

    @api.post("/alias-decisions/{id}/reverse")
    def reverse(id: int, body: Reversal, user=User, c=DB):
        require(user == "analyst")
        require(
            c.execute(
                "select 1 from org where rev=%s for update", (body.revision,)
            ).fetchone(),
            "Реестр изменился. Обновите журнал",
            409,
        )
        row = c.execute("select * from alias_decisions where id=%s", (id,)).fetchone()
        require(row, "Запись не найдена", 404)
        operation = "restore" if row["operation"] == "remove" else "remove"
        data = {
            **row["record"],
            "restore_from": id,
            "operation": operation,
            "reason": body.reason,
        }
        if body.target:
            require(operation == "restore", "Сначала согласуйте отмену привязки", 409)
            data["system_id"] = body.target
        check(c, data)
        require(
            not c.execute(
                """select 1 from changes where status in ('draft','in_review','approved')
                  and base=%s and body @> %s""",
                (body.revision, Jsonb([["aliases", {"restore_from": id}]])),
            ).fetchone(),
            "Проект отмены уже создан",
            409,
        )
        answer = draft(c, user, [["aliases", data]], body.revision)
        event(
            c, user, "alias_reversal_requested", {"entry": id, "change": answer["id"]}
        )
        return answer
