"""Manage existing, issuer-verified principals without exposing OIDC subjects."""

import os
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .core import event, require, roles

MANAGED = [role for role in roles if role != "security"]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    expected: str = Field(pattern=r"^[0-9]{1,10}$")
    action: str = Field(min_length=1, max_length=24)
    reason: str = Field(min_length=3, max_length=200)


def issuer(c, user):
    require(user == "security" and hasattr(user, "actor"))
    configured = os.environ.get("OIDC_ISSUER")
    operator = c.execute(
        """select issuer from principals where id=%s and issuer=%s
        and role='security' and enabled for share""",
        (UUID(user.actor), configured),
    ).fetchone()
    require(operator, "Роль изменилась. Выполните вход заново", 403)
    return operator["issuer"]


def register(api, User, DB):
    @api.get("/access/principals")
    def list_principals(after: UUID | None = None, user=User, c=DB):
        current = issuer(c, user)
        rows = c.execute(
            """select p.id,p.role,p.enabled,p.xmin::text as version,
               people.display_name,people.team
               from principals p left join people on people.principal=p.id
               where p.issuer=%s and p.role=any(%s)
               and (%s::uuid is null or p.id>%s) order by p.id limit 26""",
            (current, MANAGED, after, after),
        ).fetchall()
        return {
            "rows": rows[:25],
            "roles": MANAGED,
            "next_after": rows[24]["id"] if len(rows) > 25 else None,
        }

    @api.put("/access/principals/{id}")
    def change_principal(id: UUID, decision: Decision, user=User, c=DB):
        current = issuer(c, user)
        require(decision.action in ["disable", *MANAGED], "Выберите штатную роль", 422)
        row = c.execute(
            """select role,enabled,xmin::text version from principals
            where id=%s and issuer=%s and role=any(%s) for update""",
            (id, current, MANAGED),
        ).fetchone()
        require(row, "Участник недоступен", 404)
        require(row["version"] == decision.expected, "Права уже изменены", 412)
        require(row["enabled"], "Запись выключена", 409)
        revoke = decision.action == "disable"
        require(revoke or row["role"] != decision.action, "Выберите новую роль", 422)
        target_role = row["role"] if revoke else decision.action
        # The existing database trigger revokes sessions and queued jobs
        # atomically when an operator changes either of these columns.
        c.execute(
            "update principals set role=%s,enabled=%s where id=%s",
            (target_role, not revoke, id),
        )
        event(
            c,
            user,
            "principal_access",
            {
                "principal": str(id),
                "previous": row["role"],
                "role": target_role,
                "enabled": not revoke,
                "reason": decision.reason,
            },
        )
        return {"id": id, "role": target_role, "enabled": not revoke}
