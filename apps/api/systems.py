from typing import Literal

from fastapi import Header, Response
from pydantic import BaseModel, ConfigDict, Field

from .core import draft, require, roles, visible


class Card(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=150)
    purpose: str = Field(min_length=1, max_length=500)
    domain: str = Field(min_length=1, max_length=100)
    owner_group: str = Field(min_length=1, max_length=100)
    deputy: str = Field(default="", max_length=100)
    support: str = Field(default="", max_length=100)
    vendor: str = Field(default="", max_length=100)
    sla: str = Field(default="", max_length=100)
    zone: Literal["", "Внутренняя", "Внешняя", "DMZ"] = ""
    criticality: Literal["", "low", "medium", "high"] = ""


def get_system(c, user, code):
    record = c.execute(
        f"select uid,data from {visible(user, 'systems')} where id=%s", (code,)
    ).fetchone()
    require(record, "Система не найдена", 404)
    return record


def register(api, User, DB):
    @api.get("/systems/{code}")
    def details(code: str, response: Response, user=User, c=DB):
        org = c.execute("select rev from org for share").fetchone()
        require(org, "Организация не настроена", 409)
        record = get_system(c, user, code)
        response.headers["ETag"] = f'"{org["rev"]}"'
        links = c.execute(
            f"select data,count(*) over() as total from {visible(user, 'flows')} where sender=%s or receiver=%s order by id limit 150",
            (code, code),
        ).fetchall()
        history = []
        if user in roles[1:5]:
            history = c.execute(
                """select id,rev,published_at,author,d->1 as data from changes cross join lateral jsonb_array_elements(body) d
             where status='published' and d->>0='systems' and d->1->>'external_id'=%s order by rev desc limit 50""",
                (code,),
            ).fetchall()
        return {
            **record,
            "aliases": c.execute(
                "select alias,environment from aliases where system_id=%s order by alias",
                (code,),
            ).fetchall(),
            "base": org["rev"],
            "flows": [x["data"] for x in links],
            "total": links[0]["total"] if links else 0,
            "history": history,
        }

    @api.post("/systems/{code}/changes")
    def modify(
        code: str,
        action: Literal["edit", "archive", "restore", "copy"],
        if_match: str = Header(),
        card: Card | None = None,
        new_code: str = "",
        user=User,
        c=DB,
    ):
        require(user == "analyst")
        org = c.execute("select rev from org for update").fetchone()
        require(org, "Организация не настроена", 409)
        require(
            if_match == f'"{org["rev"]}"',
            "Карточка устарела. Сверьте историю и повторите изменение",
            412,
        )
        data = get_system(c, user, code)["data"]
        if action == "edit":
            require(card is not None, "Заполните карточку", 422)
            data.update(card.model_dump())
        elif action == "copy":
            require(
                new_code.strip()
                and not c.execute(
                    "select id from systems where id=%s", (new_code,)
                ).fetchone(),
                "Нужен новый уникальный код",
                409,
            )
            data["external_id"] = new_code
            data.pop("lifecycle", None)
            if card:
                data.update(card.model_dump())
        elif action == "archive":
            data["lifecycle"] = "archived"
        else:
            data["lifecycle"] = "active"
        return draft(c, user, [["systems", data]], org["rev"])
