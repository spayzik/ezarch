import os
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import Header, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from .core import PERSON_REFERENCE_FIELDS, draft, require, roles, visible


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


OWNER_ROLES = PERSON_REFERENCE_FIELDS
PROFILE_CHECKS = (
    "name",
    "purpose",
    "domain",
    "owner_group",
    "description",
    "criticality",
    "support",
    "prod_environment",
    "test_environment",
    "data_classification",
)


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    full_name: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=2000)
    department: str = Field(default="", max_length=150)
    business_processes: str = Field(default="", max_length=500)
    capabilities: str = Field(default="", max_length=1000)
    architect: str = Field(default="", max_length=150)
    contractor: str = Field(default="", max_length=150)
    product_version: str = Field(default="", max_length=100)
    dev_environment: str = Field(default="", max_length=150)
    preprod_environment: str = Field(default="", max_length=150)
    infrastructure: str = Field(default="", max_length=1000)
    support_until: date | None = None
    technology_status: Literal["", "current", "legacy", "obsolete"] = ""
    decision_basis: str = Field(default="", max_length=500)
    technologies: str = Field(default="", max_length=500)
    prod_environment: str = Field(default="", max_length=150)
    test_environment: str = Field(default="", max_length=150)
    hosting: Literal[
        "", "on_premises", "private_cloud", "public_cloud", "saas", "hybrid"
    ] = ""
    operation_status: Literal[
        "", "planned", "pilot", "live", "maintenance", "retiring"
    ] = ""
    data_classification: Literal[
        "", "public", "internal", "confidential", "restricted"
    ] = ""
    rto_minutes: str = Field(default="", pattern=r"^[0-9]{0,6}$")
    rpo_minutes: str = Field(default="", pattern=r"^[0-9]{0,6}$")
    business_owner_id: UUID | None = None
    technical_owner_id: UUID | None = None
    analyst_id: UUID | None = None
    deputy_id: UUID | None = None


def contacts(c, *, query="", identifiers=None, lock=False):
    from .identity import DEMO

    if DEMO:
        source = "people p"
        scope = "p.demo_code is not null"
        args = []
        locked = "p"
    else:
        source = "people p join principals u on u.id=p.principal"
        scope = "u.enabled and u.issuer=%s"
        args = [os.getenv("OIDC_ISSUER")]
        locked = "p,u"
    if identifiers is not None:
        if not identifiers:
            return []
        scope += " and p.id=any(%s::uuid[])"
        args.append(identifiers)
    elif query:
        scope += " and (strpos(lower(p.display_name),lower(%s))>0 or strpos(lower(p.team),lower(%s))>0)"
        args.extend([query, query])
    return c.execute(
        f"""select p.id::text,p.display_name,p.team from {source} where {scope}
        order by lower(p.display_name),p.id
        {"limit 21" if identifiers is None else ""}
        {"for share of " + locked if lock else ""}""",
        args,
    ).fetchall()


def check_owner_assignment(c, data, previous, status):
    revised = {
        key: data.get(key)
        for key in OWNER_ROLES
        if data.get(key) != (previous or {}).get(key)
    }
    if not revised:
        return
    chosen = sorted({value for value in revised.values() if value})
    require(
        len(contacts(c, identifiers=chosen, lock=True)) == len(chosen),
        "Ответственный больше не доступен в каталоге. Укажите другого сотрудника.",
        status,
    )
    require(
        not data.get("deputy_id")
        or data["deputy_id"]
        not in (data.get("business_owner_id"), data.get("technical_owner_id")),
        "Владелец и резервный ответственный должны различаться",
        status,
    )


def current_base(c, if_match):
    org = c.execute("select rev from org for update").fetchone()
    require(org, "Организация не настроена", 409)
    require(
        if_match == f'"{org["rev"]}"',
        "Карточка устарела. Сверьте историю и повторите изменение",
        412,
    )
    return org["rev"]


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
        history = c.execute(
            """select id,rev,published_at,author,d->1 as data from changes cross join lateral jsonb_array_elements(body) d
             where status='published' and d->>0='systems' and d->1->>'external_id'=%s order by rev desc limit %s""",
            (code, 50 if user in roles[1:5] else 1),
        ).fetchall()
        missing = [
            key for key in PROFILE_CHECKS if not (record["data"].get(key) or "").strip()
        ]
        selected_owners = {key: record["data"].get(key) for key in OWNER_ROLES}
        current_owners = {}
        if user in roles[1:5]:
            active = {
                entry["id"]: entry
                for entry in contacts(
                    c,
                    identifiers=sorted(
                        {value for value in selected_owners.values() if value}
                    ),
                )
            }
            current_owners = {
                key: {
                    "id": value,
                    "active": value in active,
                    "person": active.get(value),
                }
                for key, value in selected_owners.items()
                if value
            }
        reflected = c.execute(
            "select max(verified_at) as verified_at from attestations where system_id=%s",
            (code,),
        ).fetchone()
        sources = []
        if user in roles[1:5]:
            sources = c.execute(
                """select e.namespace,e.change_id,c.rev,c.published_at
                   from import_evidence e join changes c on c.id=e.change_id
                   where e.kind='systems' and e.external_id=%s and c.status='published'
                   order by c.rev desc limit 5""",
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
            "history": history if user in roles[1:5] else [],
            "published_at": history[0]["published_at"] if history else None,
            "verified_at": reflected["verified_at"],
            "completeness": {
                "filled": len(PROFILE_CHECKS) - len(missing),
                "total": len(PROFILE_CHECKS),
                "missing": missing,
            },
            "responsibilities": current_owners,
            "profile_sources": sources,
        }

    @api.get("/systems/{code}/owner-candidates")
    def owner_candidates(
        code: str, q: str = Query(default="", max_length=120), user=User, c=DB
    ):
        require(user == "analyst")
        get_system(c, user, code)
        rows = contacts(c, query=q.strip())
        return {"people": rows[:20], "more": len(rows) > 20}

    @api.post("/systems/{code}/profile")
    def update_profile(
        code: str, profile: Profile, if_match: str = Header(), user=User, c=DB
    ):
        require(user == "analyst")
        base = current_base(c, if_match)
        previous = get_system(c, user, code)["data"]
        updates = profile.model_dump(mode="json", exclude_unset=True)
        data = {
            **previous,
            **{
                key: value
                for key, value in updates.items()
                if key in previous or value not in ("", None)
            },
        }
        check_owner_assignment(c, data, previous, 422)
        return draft(c, user, [["systems", data]], base)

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
        base = current_base(c, if_match)
        data = get_system(c, user, code)["data"]
        if action == "edit":
            require(card is not None, "Заполните карточку", 422)
            data.update(card.model_dump(exclude_unset=True))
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
            for key in OWNER_ROLES:
                data.pop(key, None)
            if card:
                data.update(card.model_dump(exclude_unset=True))
        elif action == "archive":
            data["lifecycle"] = "archived"
        else:
            data["lifecycle"] = "active"
        return draft(c, user, [["systems", data]], base)
