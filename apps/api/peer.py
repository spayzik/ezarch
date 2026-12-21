from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .core import draft, event, require, who


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["confirm", "reject"]
    note: str = Field(min_length=1, max_length=512)


Text = Annotated[str, Field(min_length=1, max_length=128)]


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    external_id: Text
    interaction_id: Text
    interaction_name: Text
    local_code: Text
    label: Text
    format: Text
    transport: Text
    owner_group: Text
    role: Literal["event", "request", "response"]
    reply_to: str = Field(default="", max_length=128)


def endpoint(item):
    if "participants" in item:
        return tuple(x["id"] for x in item["participants"])
    if "survey" in item:
        return item["survey"]["external_id"], item["survey"].get("peer", "")
    route = item.get("route", {})
    return route.get("sender", ""), route.get("receiver_alias", "")


def verify_observation(c, row):
    # sync() locks the same source while storing its samples. A poll can
    # precede this decision or follow it, never change the endpoints mid-check.
    c.execute("select 1 from sources where name=%s for share", (row["source"],))
    samples = c.execute(
        """select distinct sender,receiver from call_samples
       where (source,environment,external_id,observed) in (
         select source,environment,external_id,max(observed) from call_samples
         where source=%s and environment=%s and external_id=%s group by 1,2,3) limit 2""",
        (row["source"], row["environment"], row["evidence"]["title"]),
    ).fetchall()
    require(len(samples) == 1, "Нет однозначного актуального наблюдения", 409)
    for side, end in zip(
        ("sender", "receiver"), row["evidence"]["participants"], strict=True
    ):
        observed = samples[0][side]
        valid = (
            observed == end["id"]
            if end["reason"] == "ID"
            else c.execute(
                """select 1 from aliases
          where source=%s and environment=%s and alias=%s and system_id=%s""",
                (row["source"], row["environment"], observed, end["id"]),
            ).fetchone()
        )
        require(valid, "Стороны вызова изменились. Повторите опрос и согласование", 409)


def verify_publication(c, change):
    row = c.execute(
        """select p.source,p.environment,p.evidence from proposals p
        join peer_reviews r on p.id=r.proposal where p.change_id=%s and p.evidence ? 'participants'
        and r.decision='confirm'""",
        (change["id"],),
    ).fetchone()
    if not row:
        return
    verify_observation(c, row)
    for kind, flow in change["body"]:
        if kind == "flows":
            require(
                (flow["sender"], flow["receiver"]) == endpoint(row["evidence"])
                and flow["environment"] == row["environment"],
                "Стороны не соответствуют подтверждённому наблюдению",
                409,
            )


def register(api, User, DB):
    @api.get("/peer-reviews")
    def list_requests(user=User, c=DB):
        require(user in ("analyst", "architect", "receiver"))
        sql = """select p.id,p.evidence,p.environment,p.change_id,r.requested,r.decision,r.note,r.answered
            from proposals p left join peer_reviews r on p.id=r.proposal
            where (p.evidence ? 'participants' or nullif(p.evidence->'survey'->>'peer','') is not null
              or (nullif(p.evidence->'route'->>'sender','') is not null and nullif(p.evidence->'route'->>'receiver_alias','') is not null)) and p.status<>'reject' """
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
                    {
                        **row,
                        "sender": a,
                        "peer": b,
                        "description": evidence["title"],
                        "matched": not row["change_id"]
                        and bool(evidence.get("participants"))
                        and all(
                            e["reason"] in ("ID", "алиас")
                            for e in evidence["participants"]
                        ),
                    }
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

    @api.post("/peer-reviews/{id}/draft")
    def propose(id: int, body: Message, user=User, c=DB):
        require(user == "analyst")
        rev = c.execute("select rev from org for update").fetchone()["rev"]
        row = c.execute(
            """select p.evidence,p.environment,p.source from proposals p
           join peer_reviews r on p.id=r.proposal where p.id=%s and r.decision='confirm'
           and p.status in ('sent','pending') for update of p""",
            (id,),
        ).fetchone()
        require(row, "Нужна подтверждённая заявка", 409)
        ends = row["evidence"].get("participants", [])
        require(
            len(ends) == 2 and all(x["reason"] in ("ID", "алиас") for x in ends),
            "Нужно сопоставление участников",
            409,
        )
        sender, receiver = endpoint(row["evidence"])
        verify_observation(c, row)
        require(
            not c.execute(
                """select 1 from flows where id=%s or (data->>'interaction_id'=%s and
            data->>'local_code'=%s and data->>'environment'=%s)""",
                (
                    body.external_id,
                    body.interaction_id,
                    body.local_code,
                    row["environment"],
                ),
            ).fetchone(),
            "Поток или шаг уже существует",
            409,
        )
        require(
            (body.role == "response") == bool(body.reply_to),
            "Укажите запрос только для ответа",
            422,
        )
        if body.reply_to:
            require(
                c.execute(
                    """select 1 from flows where id=%s and sender=%s and receiver=%s
               and data->>'environment'=%s and data->>'interaction_id'=%s and data->>'role'='request'""",
                    (
                        body.reply_to,
                        receiver,
                        sender,
                        row["environment"],
                        body.interaction_id,
                    ),
                ).fetchone(),
                "Нет встречного запроса",
                422,
            )
        flow = dict(
            body.model_dump(),
            sender=sender,
            receiver=receiver,
            environment=row["environment"],
        )
        change = draft(c, user, [["flows", flow]], rev)
        c.execute(
            "update proposals set status='draft',change_id=%s,actor=%s where id=%s",
            (change["id"], who(user), id),
        )
        return change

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
