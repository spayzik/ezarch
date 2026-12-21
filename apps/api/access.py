from fastapi import Header
from pydantic import BaseModel, Field

from .core import event, require, who


class Scope(BaseModel):
    domains: list[str] = Field(max_length=500)
    hidden: list[str] = Field(max_length=5000)


def invalidate(c):
    # A completed response can contain fields that have just been withdrawn.
    # Cancellation also fences off late writes by in-flight workers.
    c.execute("""update jobs set status='cancelled',payload='{}',result='{"error":"Права или данные изменились. Повторите запрос."}',
                 lease=null,finished=now() where (actor in ('auditor','sales_reader') or actor in (select id::text from principals where role in ('auditor','sales_reader'))) and status<>'cancelled'""")


def scope_version(c, user):
    if user in ("finance", "director"):
        # An empty perimeter and unrestricted access are different values.
        row = c.execute(
            "select updated::text as version from finance_scopes where actor=%s",
            (who(user),),
        ).fetchone()
        return row["version"] if row else "all"
    if user == "auditor":
        return c.execute("select version from audit_scope").fetchone()["version"]
    return None


def register(api, User, DB):
    @api.get("/access/version")
    def version(user=User, c=DB):
        require(user in ("auditor", "sales_reader", "finance", "director"))
        return {
            "version": scope_version(c, user),
            "revision": c.execute("select (select rev from org) rev").fetchone()["rev"],
        }

    @api.get("/access")
    def current(user=User, c=DB):
        require(user == "security")
        return {
            **c.execute("select version,domains,hidden from audit_scope").fetchone(),
            "available": [
                r["domain"]
                for r in c.execute(
                    "select distinct data->>'domain' as domain from systems order by domain"
                )
            ],
            "log": c.execute(
                "select created,actor,detail from events where action='scope' order by id desc limit 25"
            ).fetchall(),
        }

    @api.get("/access/fields")
    def field_names(q: str = "", user=User, c=DB):
        require(user == "security")
        return c.execute(
            """select id,flow,data->>'path' as path from fields
             where strpos(lower(id||' '||flow||' '||(data->>'path')),lower(%s))>0 order by id limit 50""",
            (q,),
        ).fetchall()

    @api.put("/access")
    def update(body: Scope, if_match: str = Header(), user=User, c=DB):
        require(user == "security")
        domains = sorted(set(body.domains))
        hidden = sorted(set(body.hidden))
        row = c.execute("select * from audit_scope for update").fetchone()
        require(
            if_match == f'"{row["version"]}"',
            "Права уже изменены. Загрузите текущую версию.",
            412,
        )
        require(
            c.execute(
                "select count(distinct data->>'domain') n from systems where data->>'domain'=any(%s)",
                (domains,),
            ).fetchone()["n"]
            == len(domains),
            "Неизвестный домен",
            422,
        )
        new_ids = list(set(hidden) - set(row["hidden"]))
        require(
            c.execute(
                "select count(*) n from fields where id=any(%s)", (new_ids,)
            ).fetchone()["n"]
            == len(new_ids),
            "Неизвестное поле",
            422,
        )
        saved = c.execute(
            "update audit_scope set version=version+1,domains=%s,hidden=%s returning version",
            (domains, hidden),
        ).fetchone()
        invalidate(c)
        event(c, user, "scope", {**saved, "domains": domains, "hidden": hidden})
        return saved
