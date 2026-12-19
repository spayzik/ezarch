from typing import Literal
from uuid import UUID

from fastapi import Header
from pydantic import BaseModel, ConfigDict, Field

from .core import Jsonb, require, roles, who

Target = Literal["systems", "flows", "fields", "contracts"]


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Target
    target: str = Field(min_length=1, max_length=250)
    revision: int | None = None
    text: str = Field(min_length=1, max_length=1000)
    mention: UUID | None = None
    reply: int | None = None


def check(c, user, kind, target, revision):
    require(user in roles[1:5])
    if kind == "contracts":
        found = c.execute(
            "select 1 from contract_versions where flow=%s and revision=%s",
            (target, revision),
        ).fetchone()
    else:
        require(
            kind in ("systems", "flows", "fields") and revision is None,
            "Проверьте объект",
            422,
        )
        found = c.execute(f"select 1 from {kind} where id=%s", (target,)).fetchone()
    require(found, "Объект не найден", 404)


def register(api, User, DB):
    @api.post("/comments")
    def add(
        data: Message,
        idempotency_key: str = Header(default="", max_length=128),
        user=User,
        c=DB,
    ):
        check(c, user, data.kind, data.target, data.revision)
        content = data.model_dump(mode="json")
        if idempotency_key:
            # Recheck access even on a replay. Serialize just this actor and request.
            c.execute(
                "select pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",
                (who(user), idempotency_key),
            )
            previous = c.execute(
                """select e.id,e.detail from comment_receipts r join events e on r.message=e.id
                where r.actor=%s and r.request_id=%s""",
                (who(user), idempotency_key),
            ).fetchone()
            if previous:
                require(
                    all(previous["detail"].get(k) == v for k, v in content.items()),
                    "Ключ использован для другого комментария",
                    409,
                )
                return {"id": previous["id"]}
        if data.reply is not None:
            require(
                c.execute(
                    """select 1 from events where id=%s and action='comment'
              and coalesce(detail->>'kind','fields')=%s and coalesce(detail->>'target',detail->>'field')=%s
              and (detail->>'revision')::int is not distinct from %s""",
                    (data.reply, data.kind, data.target, data.revision),
                ).fetchone(),
                "Проверьте исходное сообщение",
                422,
            )
        if data.mention:
            person = c.execute(
                """select p.display_name from people p left join principals u on p.principal=u.id
                 where p.id=%s and (p.demo_code is not null or (u.enabled and u.role=any(%s)))""",
                (data.mention, roles[1:5]),
            ).fetchone()
            require(person, "Участник недоступен", 422)
            content["display"] = person["display_name"]
        if data.kind == "fields":
            content["field"] = data.target
        message = c.execute(
            "insert into events(actor,action,detail) values(%s,'comment',%s) returning id",
            (who(user), Jsonb(content)),
        ).fetchone()

        if idempotency_key:
            c.execute(
                "insert into comment_receipts(actor,request_id,message) values(%s,%s,%s)",
                (who(user), idempotency_key, message["id"]),
            )
        return message

    @api.get("/comments")
    def read(
        kind: Target,
        target: str,
        revision: int | None = None,
        before: int = 2147483647,
        user=User,
        c=DB,
    ):
        check(c, user, kind, target, revision)
        return {
            "messages": c.execute(
                """select id,actor,created,detail from events where action='comment'
           and coalesce(detail->>'kind','fields')=%s and coalesce(detail->>'target',detail->>'field')=%s
           and (detail->>'revision')::int is not distinct from %s and id<%s order by id desc limit 50""",
                (kind, target, revision, before),
            ).fetchall(),
            "people": c.execute(
                """select p.id,p.display_name,p.team from people p left join principals u on p.principal=u.id
              where p.demo_code is not null or (u.enabled and u.role=any(%s)) order by p.display_name limit 200""",
                (roles[1:5],),
            ).fetchall(),
        }
