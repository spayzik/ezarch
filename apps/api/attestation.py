from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .core import draft, event, require


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["source", "system"]
    target: str = Field(min_length=1, max_length=150)
    owner_group: str = Field(min_length=1, max_length=80)
    days: int = Field(ge=1, le=3650)
    enabled: bool = True


def reconcile(c):
    c.execute("""update review_tasks t set closed=now(), reason=case when d.enabled then 'verified' else 'disabled' end
      from due_reviews d where (d.target,d.kind)=(t.target,t.kind) and not d.overdue and t.closed is null""")
    c.execute("""insert into review_tasks(kind,target,owner_group) select kind,target,owner_group
        from due_reviews where overdue on conflict(kind,target) where closed is null
        do update set owner_group=excluded.owner_group where review_tasks.owner_group<>excluded.owner_group""")


def register(api, User, DB):
    @api.get("/schedules")
    def list_reviews(user=User, c=DB):
        require(user in ("analyst", "architect"))
        rows = c.execute("""select d.*,t.id,t.change_id,chg.status from due_reviews d
           left join review_tasks t on d.kind=t.kind and d.target=t.target and t.closed is null
           left join changes chg on t.change_id=chg.id order by d.overdue desc,d.kind,d.target""").fetchall()
        sources = [r for r in rows if r["kind"] == "source" and r["enabled"]]
        return {
            "rows": rows,
            "expected": len(sources),
            "fresh": sum(not r["overdue"] for r in sources),
        }

    @api.put("/schedules")
    def schedule(rule: Schedule, user=User, c=DB):
        require(user == "architect")
        if rule.kind == "system":
            require(
                c.execute(
                    "select 1 from systems where id=%s", (rule.target,)
                ).fetchone(),
                "Система не найдена",
                404,
            )
        else:
            require(
                rule.target.startswith(
                    (
                        "calls/",
                        "routes/",
                        "openapi/",
                        "survey/",
                        "kafka/",
                        "kubernetes/",
                        "gateway/",
                        "github/",
                        "gitlab/",
                        "1c/",
                        "excel/",
                    )
                ),
                "Выберите доступный технический источник",
                422,
            )
        c.execute(
            """insert into schedules values(%s,%s,%s,%s,%s) on conflict(kind,target)
         do update set owner_group=excluded.owner_group,days=excluded.days,enabled=excluded.enabled""",
            (rule.kind, rule.target, rule.owner_group, rule.days, rule.enabled),
        )
        reconcile(c)
        event(c, user, "schedule", rule.model_dump())
        return True

    @api.post("/schedules/{id}/attest")
    def attest(id: int, user=User, c=DB):
        require(user == "analyst")
        rev = c.execute("select rev from org for update").fetchone()["rev"]
        row = c.execute(
            """select s.data,t.change_id,chg.status,chg.base from review_tasks t
          join systems s on t.kind='system' and s.id=t.target left join changes chg on t.change_id=chg.id
          where t.id=%s and t.closed is null for update of t""",
            (id,),
        ).fetchone()
        require(row, "Задание недоступно", 404)
        if row["change_id"] and row["status"] != "rejected" and row["base"] == rev:
            return {"id": row["change_id"]}
        data = {
            **row["data"],
            "attestation_request": str(id) + "-" + str(row["change_id"] or 0),
        }
        result = draft(c, user, [["systems", data]], rev)
        c.execute(
            "update review_tasks set change_id=%s where id=%s", (result["id"], id)
        )
        return result


def complete(c, change, rev):
    c.execute(
        """insert into attestations(system_id,revision) select target,%s from review_tasks
        where kind='system' and change_id=%s and closed is null""",
        (rev, change),
    )
    if c.rowcount:
        reconcile(c)
