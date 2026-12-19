from hashlib import sha256
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .core import event, require, roles, who

READERS = roles[1:5]
Label = Annotated[str, Field(min_length=1, max_length=150)]


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    system_id: Label
    title: Label
    source: Label
    body: str = Field(min_length=1, max_length=50000)


def search(c, user, q, system=None):
    require(user in READERS)
    return c.execute(
        """select id,system_id,title,source,revision,created,
          ts_headline('russian',body,query,'MaxWords=25, MinWords=8, StartSel=«, StopSel=»') snippet
          from documents,websearch_to_tsquery('russian',%s) query
          where content @@ query and (%s::text is null or system_id=%s)
          order by ts_rank(content,query) desc,created desc limit 20""",
        (q, system, system),
    ).fetchall()


def register(api, User, DB):
    @api.post("/documents")
    def add(data: Document, user=User, c=DB):
        require(user == "analyst")
        require(
            all("\x00" not in v for v in data.model_dump().values()),
            "Недопустимый символ",
            422,
        )
        org = c.execute("select rev from org for share").fetchone()
        require(
            org
            and c.execute(
                "select id from systems where id=%s", (data.system_id,)
            ).fetchone(),
            "Система не найдена",
            404,
        )
        checksum = sha256(data.body.encode()).hexdigest()
        row = c.execute(
            """insert into documents(system_id,title,source,body,checksum,revision,actor)
          values(%s,%s,%s,%s,%s,%s,%s) on conflict do nothing returning id""",
            (
                data.system_id,
                data.title,
                data.source,
                data.body,
                checksum,
                org["rev"],
                who(user),
            ),
        ).fetchone()
        if row:
            event(c, user, "document", str(row["id"]))
        return (
            row
            or c.execute(
                "select id from documents where system_id=%s and source=%s and checksum=%s",
                (data.system_id, data.source, checksum),
            ).fetchone()
        )

    @api.get("/documents")
    def browse(system: str, q: str = "", user=User, c=DB):
        require(user in READERS)
        if q:
            return search(c, user, q, system)
        return c.execute(
            "select id,title,source,created,revision from documents where system_id=%s order by created desc limit 50",
            (system,),
        ).fetchall()

    @api.get("/documents/{id}")
    def details(id: UUID, user=User, c=DB):
        require(user in READERS)
        row = c.execute(
            "select id,title,system_id,source,body,created,checksum,revision from documents where id=%s",
            (id,),
        ).fetchone()
        require(row, "Материал не найден", 404)
        return row
