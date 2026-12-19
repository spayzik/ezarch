from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .core import event, require, who


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["confirm", "reject"]
    note: str = Field(min_length=1, max_length=512)


def endpoint(item):
    if "survey" in item:
        return item["survey"]["external_id"], item["survey"]["peer"]
    route = item.get("route", {})
    return route.get("sender", ""), route.get("receiver_alias", "")


def register(api, User, DB):
    @api.get("/peer-reviews")
    def list_requests(user=User, c=DB):
        require(user in ("analyst", "architect", "receiver"))
        sql = """select p.id,p.evidence,p.environment,r.requested,r.decision,r.note,r.answered
            from proposals p left join peer_reviews r on p.id=r.proposal
            where (p.evidence ? 'survey' or p.evidence ? 'route') and p.status<>'reject' """
        args = ()
        if user == "receiver":
            sql += "and r.recipient=%s "
            args = (who(user),)
        rows = c.execute(sql + "order by p.id desc limit 100", args).fetchall()
        paths = []
        for row in rows:
            evidence = row.pop("evidence")
            a, b = endpoint(evidence)
            if a and b:
                paths.append(
                    {**row, "sender": a, "peer": b, "description": evidence["title"]}
                )
        recipients = []
        if user == "analyst":
            if hasattr(user, "actor"):
                recipients = c.execute(
                    """select u.id::text,p.display_name,p.team from principals u join people p on u.id=p.principal
                    where u.role='receiver' and u.enabled and u.issuer=(select issuer from principals where id::text=%s)
                    order by p.display_name""",
                    (who(user),),
                ).fetchall()
            else:
                recipients = [
                    {"id": "receiver", "display_name": "Получатель", "team": "Демо"}
                ]
        return {"paths": paths, "recipients": recipients}

    @api.post("/peer-reviews/{id}/request")
    def request(id: int, recipient: str, user=User, c=DB):
        require(user == "analyst")
        row = c.execute(
            "select evidence from proposals where id=%s and status<>'reject' for update",
            (id,),
        ).fetchone()
        require(
            row and all(endpoint(row["evidence"])), "Нет предполагаемого маршрута", 404
        )
        if hasattr(user, "actor"):
            require(
                c.execute(
                    """select 1 from principals u join people p on p.principal=u.id where u.id::text=%s
               and u.role='receiver' and u.enabled and u.issuer=(select issuer from principals where id::text=%s)""",
                    (recipient, who(user)),
                ).fetchone(),
                "Не найден получатель",
                422,
            )
        else:
            require(recipient == "receiver")
        c.execute(
            "insert into peer_reviews(proposal,requester,recipient) values(%s,%s,%s) on conflict do nothing",
            (id, who(user), recipient),
        )
        require(c.rowcount, "Запрос уже направлен", 409)
        event(c, user, "peer_request", id)
        return True

    @api.post("/peer-reviews/{id}/answer")
    def reply(id: int, body: Decision, user=User, c=DB):
        require(user == "receiver")
        c.execute(
            """update peer_reviews set responder=%s,decision=%s,note=%s,answered=now()
          where proposal=%s and recipient=%s and decision is null and exists(select from proposals where id=%s and status<>'reject')""",
            (who(user), body.decision, body.note, id, who(user), id),
        )
        require(c.rowcount, "Запрос недоступен или ответ уже дан", 409)
        event(c, user, "peer_" + body.decision, id)
        return True
