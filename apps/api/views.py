from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .core import Jsonb, event, require, visible, who

Coordinate = Annotated[float, Field(ge=-1000000, le=1000000, allow_inf_nan=False)]


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: Coordinate
    y: Coordinate


class Viewport(Position):
    zoom: float = Field(ge=0.05, le=4, allow_inf_nan=False)


class View(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=64)
    shared: bool = False
    flow: str
    layout: dict[str, Position] = Field(min_length=1, max_length=80)
    viewport: Viewport


def register(api, User, DB):
    @api.get("/views")
    def views(user=User, c=DB):
        return c.execute(
            f"""select v.id,v.title,v.shared,v.flow,v.layout,v.viewport,v.owner_id=%s mine
           from saved_views v join {visible(user, "flows")} f on v.flow=f.id
           where (v.shared or v.owner_id=%s) and not exists(
             select from jsonb_object_keys(v.layout) as keys(code)
             where not exists(select from {visible(user, "systems")} s where s.id=keys.code))
           order by v.updated desc limit 100""",
            (who(user), who(user)),
        ).fetchall()

    @api.post("/views")
    def save(view: View, user=User, c=DB):
        require(not view.shared or user == "architect")
        data = view.model_dump()
        ids = list(data["layout"])
        require(
            c.execute(
                f"select count(*) n from {visible(user, 'systems')} where id=any(%s)",
                (ids,),
            ).fetchone()["n"]
            == len(ids),
            "Проверьте доступность систем",
            422,
        )
        require(
            c.execute(
                f"select 1 from {visible(user, 'flows')} where id=%s and sender=any(%s) and receiver=any(%s)",
                (view.flow, ids, ids),
            ).fetchone(),
            "Проверьте поток и его участников",
            422,
        )
        row = c.execute(
            """insert into saved_views(owner_id,title,shared,flow,layout,viewport) values(%s,%s,%s,%s,%s,%s)
          on conflict(owner_id,title) do update set shared=excluded.shared,flow=excluded.flow,
          layout=excluded.layout,viewport=excluded.viewport,updated=now() returning id""",
            (
                who(user),
                view.title,
                view.shared,
                view.flow,
                Jsonb(data["layout"]),
                Jsonb(data["viewport"]),
            ),
        ).fetchone()
        event(c, user, "view_saved", str(row["id"]))
        return row

    @api.delete("/views/{id}")
    def remove(id: UUID, user=User, c=DB):
        c.execute(
            "delete from saved_views where id=%s and owner_id=%s", (id, who(user))
        )
        require(c.rowcount, "Вид не найден", 404)
        return True
