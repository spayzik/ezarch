from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .core import event, require, roles, who
from .directory_feed import candidates


class Person(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    principal: UUID
    display_name: str = Field(min_length=1, max_length=120)
    team: str = Field(min_length=1, max_length=96)


class Assignment(BaseModel):
    interaction: str
    duty: Literal["lead", "deputy"]
    person: UUID


def seed(c):
    if not c.execute(
        "select 1 from flows where data->>'interaction_id'='INT-142'"
    ).fetchone():
        return
    for code, name, team in (
        ("bus-lead", "Илья Волков", "bus"),
        ("erp-lead", "Анна Соколова", "erp"),
    ):
        c.execute(
            "insert into people(display_name,team,demo_code) values(%s,%s,%s) on conflict do nothing",
            (name, team, code),
        )
    c.execute("""insert into assignments(interaction,duty,person,assigned_by)
      select 'INT-142','lead',id,'demo' from people where demo_code='bus-lead'
      and not exists(select 1 from assignments where interaction='INT-142' and duty='lead') on conflict do nothing""")


def current(c, interaction):
    return c.execute(
        """select a.id,a.duty,a.valid_from,p.display_name,p.team from assignments a
           join active_people p on a.person=p.id where a.interaction=%s and a.valid_until is null order by a.duty desc""",
        (interaction,),
    ).fetchall()


def register(api, User, DB):
    @api.post("/people")
    def add_person(data: Person, user=User, c=DB):
        require(user == "security")
        row = c.execute(
            """insert into people(principal,display_name,team)
          select id,%s,%s from principals where id=%s and enabled
          on conflict(principal) do update set display_name=excluded.display_name,team=excluded.team returning id""",
            (data.display_name, data.team, data.principal),
        ).fetchone()
        require(row, "Пользователь не найден", 404)
        event(c, user, "person", str(row["id"]))
        return row

    @api.get("/assignments")
    def read(interaction: str, user=User, c=DB):
        require(user in roles[1:5])
        return {
            "active": current(c, interaction),
            "suggestions": candidates(c, interaction) if user == "architect" else [],
            "available": c.execute(
                "select * from active_people order by display_name limit 500"
            ).fetchall()
            if user == "architect"
            else [],
            "history": c.execute(
                """select p.display_name,p.team,a.duty,a.valid_from,a.valid_until
                     from assignments a join people p on p.id=a.person where interaction=%s order by a.id desc limit 50""",
                (interaction,),
            ).fetchall(),
        }

    @api.post("/assignments")
    def assign(data: Assignment, user=User, c=DB):
        require(user == "architect")
        require(
            c.execute(
                "select 1 from flows where data->>'interaction_id'=%s for update",
                (data.interaction,),
            ).fetchone(),
            "Обмен не найден",
            404,
        )
        require(
            c.execute(
                "select 1 from active_people where id=%s", (data.person,)
            ).fetchone(),
            "Нет активного сотрудника",
            422,
        )
        same = c.execute(
            "select duty,id from assignments where interaction=%s and person=%s and valid_until is null",
            (data.interaction, data.person),
        ).fetchone()
        if same:
            require(
                same["duty"] == data.duty,
                "Заместитель и ответственный должны различаться",
                409,
            )
            return {"id": same["id"]}
        c.execute(
            "update assignments set valid_until=now() where interaction=%s and duty=%s and valid_until is null",
            (data.interaction, data.duty),
        )
        row = c.execute(
            "insert into assignments(interaction,duty,person,assigned_by) values(%s,%s,%s,%s) returning id",
            (data.interaction, data.duty, data.person, who(user)),
        ).fetchone()
        event(c, user, "assign", row["id"])
        return row
