"""In-app inventory requests. Only an explicit answer becomes review evidence."""

from typing import Annotated
from uuid import uuid4

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

from .core import event, require, who
from .discovery import sync

Label = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[^\x00-\x1f]+$")]
responders = ("sender", "receiver")


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    system_code: Label
    recipient: Label


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Label
    owner: Label
    purpose: str = Field(min_length=1, max_length=1000)
    domain: Label
    peer: str = Field(default="", max_length=128)


def recipients(c, user):
    if not hasattr(user, "actor"):
        return [
            {"id": x, "team": "Демо", "display_name": label}
            for x, label in zip(responders, ("Отправитель", "Получатель"), strict=True)
        ]
    return c.execute(
        """select u.id::text, p.display_name,p.team
       from principals u join people p on u.id=p.principal
       where u.enabled and u.role=any(%s) and u.issuer=(select issuer from principals where id::text=%s)
       order by p.team,p.display_name,u.id""",
        (list(responders), who(user)),
    ).fetchall()


def register(api, User, DB):
    @api.get("/onboarding")
    def inventory(before: int | None = Query(None, ge=1), user=User, c=DB):
        require(user in ("analyst", *responders))
        admin = user == "analyst"
        rows = c.execute(
            """select r.id,r.system_code,r.team,r.created,r.answered,r.cancelled,r.proposal,p.status,
           case when %s then r.recipient end as recipient
           from owner_requests r left join proposals p on r.proposal=p.id
           where (%s or r.recipient=%s) and (%s::bigint is null or r.id<%s)
           order by r.id desc limit 31""",
            (admin, admin, who(user), before, before),
        ).fetchall()
        result = {"requests": rows[:30], "more": len(rows) > 30}
        if not admin:
            for row in result["requests"]:
                row.pop("recipient")
                row.pop("proposal")
            return result
        result["recipients"] = recipients(c, user)
        result["summary"] = c.execute("""select count(*) systems,
           count(*) filter(where nullif(trim(data->>'owner_group'),'') is null) unowned,
           (select count(*) from proposals where status in ('pending','sent')) awaiting,
           (select count(*) from owner_requests where answered is null and cancelled is null) requested,
           (select count(*) from flows) flows,
           (select count(*) from flows f where not exists(select 1 from fields p where p.flow=f.id)) unknown_contracts,
           (select count(*) from changes where status='draft') drafts
           from systems""").fetchone()
        return result

    @api.post("/onboarding/requests")
    def assign(data: Request, user=User, c=DB):
        require(user == "analyst")
        require(
            c.execute("select 1 from org").fetchone(),
            "Сначала настройте организацию",
            409,
        )
        person = next(
            (x for x in recipients(c, user) if x["id"] == data.recipient), None
        )
        require(person, "Получатель недоступен", 422)
        row = c.execute(
            """insert into owner_requests(system_code,recipient,team,requested_by)
            values(%s,%s,%s,%s) on conflict do nothing returning id""",
            (data.system_code, data.recipient, person["team"], who(user)),
        ).fetchone()
        require(row, "У этого участника уже есть открытая анкета по системе", 409)
        event(c, user, "owner_requested", row)
        return row

    @api.post("/onboarding/requests/{id}/cancel")
    def cancel(id: int, user=User, c=DB):
        require(user == "analyst")
        row = c.execute(
            """update owner_requests set cancelled=now()
           where id=%s and cancelled is null and answered is null returning id""",
            (id,),
        ).fetchone()
        require(row, "Нет открытой анкеты", 409)
        event(c, user, "owner_cancelled", row)
        return row

    @api.post("/onboarding/requests/{id}/answer")
    def answer(id: int, data: Answer, user=User, c=DB):
        require(user in responders)
        row = c.execute(
            """select * from owner_requests where id=%s and recipient=%s for update""",
            (id, who(user)),
        ).fetchone()
        require(row, "Анкета недоступна", 404)
        require(not row["answered"] and not row["cancelled"], "Анкета закрыта", 409)
        source = f"owner-{id}-{uuid4()}"
        sync(
            c,
            "survey",
            {**data.model_dump(), "external_id": row["system_code"], "source": source},
        )
        saved = c.execute(
            """update owner_requests set answered=now(),proposal=p.id
          from proposals p where owner_requests.id=%s and p.source=%s returning owner_requests.id""",
            (id, "survey/" + source),
        ).fetchone()
        require(saved, "Не удалось сохранить подтверждение", 409)
        event(c, user, "owner_answered", saved)
        return saved
