from contextlib import contextmanager

from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .db import engine

columns = {
    "systems": "external_id name domain purpose owner_group",
    "flows": "external_id interaction_id interaction_name local_code sender receiver role reply_to format label environment transport owner_group",
    "fields": "external_id flow_id contract_version path type required nullable master_id",
    "mapping": "external_id source_field target_field rule",
}
tables = {**columns, "aliases": "external_id system_id source environment alias"}
roles = [
    "reader",
    "analyst",
    "sender",
    "receiver",
    "architect",
    "finance",
    "director",
    "ops",
    "sales_reader",
    "auditor",
    "security",
]


@contextmanager
def tx():
    with (
        engine.begin() as c,
        c.connection.driver_connection.cursor(row_factory=dict_row) as cur,
    ):
        yield cur


def who(user):
    return getattr(user, "actor", user)


def event(c, user, action, detail):
    c.execute(
        "insert into events(actor,action,detail) values(%s,%s,%s)",
        (who(user), action, Jsonb(detail)),
    )


def require(ok, msg="Недостаточно прав", status=403):
    if not ok:
        raise HTTPException(status, msg)


field_roles = roles[1:5] + ["auditor"]


PERSON_REFERENCE_FIELDS = (
    "business_owner_id",
    "technical_owner_id",
    "analyst_id",
    "deputy_id",
)


def visible(user, k):
    require(user in roles and k in columns)
    if k in ("fields", "mapping"):
        require(user in field_roles)
    sales = "select * from systems where data->>'domain'='Продажи'"
    if user == "auditor":
        table = "scoped_" + k
    elif user == "sales_reader":
        table = (
            f"({sales})"
            if k == "systems"
            else f"""(select f.* from flows f join ({sales}) a on a.id=f.sender
              join ({sales}) b on b.id=f.receiver)"""
        )
    else:
        table = k
    if k == "systems" and user not in roles[1:5]:
        keys = ",".join(f"'{field}'" for field in PERSON_REFERENCE_FIELDS)
        return f"(select id,uid,data-array[{keys}] as data from {table} visible_system)"
    return table


def catalog(c, user):
    return {
        k: [
            r["data"]
            for r in c.execute(
                f"select data from {visible(user, k)} order by id limit 150"
            )
        ]
        for k in columns
        if k not in ("fields", "mapping") or user in field_roles
    }


def parse(files, delimiter=",", profile=None):
    from .imports import extract

    result = []
    for row in extract(files, delimiter, profile)["rows"]:
        require(
            not row["error"],
            f"{row['file']}, строка {row['line']} · {row['error']}",
            422,
        )
        result.append([row["kind"], row["data"]])
    return result


def validate(c, items):
    ids = {k: set() for k in tables}
    diff = []
    references = {
        "system_id": "systems",
        "sender": "systems",
        "receiver": "systems",
        "master_id": "systems",
        "flow_id": "flows",
        "reply_to": "flows",
        "source_field": "fields",
        "target_field": "fields",
    }
    needed = {k: set() for k in tables}
    for kind, record in items:
        require(kind in tables, "Неизвестный вид записи", 422)
        needed[kind].add(record.get("external_id"))
        for attr, parent in references.items():
            if record.get(attr):
                needed[parent].add(record[attr])
    # Bulk snapshots are under the same org lock as draft()/advance().
    current = {
        k: (
            {
                r["id"]: r
                for r in c.execute(
                    f"select id,data from {k} where id=any(%s)", (list(keys),)
                )
            }
            if keys
            else {}
        )
        for k, keys in needed.items()
    }
    for k, d in items:
        require(
            k in tables and all(d.get(a) for a in tables[k].split() if a != "reply_to"),
            "Заполните обязательные поля",
            422,
        )
        i = d["external_id"]
        require(i not in ids[k], "Повтор кода " + i, 422)
        ids[k].add(i)
        old = current[k].get(i)
        if k == "aliases" and d.get("restore_from"):
            from .alias_ledger import check

            check(c, d)
        elif k == "aliases":
            require(
                not old or old["data"] == d,
                "Алиас уже закреплён за другой системой",
                409,
            )
            require(
                not c.execute(
                    "select 1 from systems where id=%s and id<>%s",
                    (d["alias"], d["system_id"]),
                ).fetchone(),
                "Совпадает с кодом другой системы",
                409,
            )
        if k == "systems" and not old:
            require(
                not c.execute("select 1 from aliases where alias=%s", (i,)).fetchone(),
                "Код уже используется как алиас",
                409,
            )
        if old and k in ("systems", "flows", "fields"):
            # Imports own only their declared columns, never lifecycle or manual metadata.
            for key, value in old["data"].items():
                d.setdefault(key, value)
        if k == "flows" and not old:
            require(
                not any(
                    current["systems"].get(d[key], {}).get("data", {}).get("lifecycle")
                    == "archived"
                    for key in ("sender", "receiver")
                ),
                "Нельзя создавать потоки с архивной системой",
                409,
            )
        if not old or old["data"] != d:
            diff.append([k, d])
    for k, d in items:
        for key, table in references.items():
            i = d.get(key)
            if i:
                require(
                    i in ids[table] or i in current[table],
                    f"Нет зависимости {i}",
                    422,
                )
    return diff


def draft(c, user, items, base):
    from .identity import lock_current_role

    require(user == "analyst")
    lock_current_role(c, user)
    require(
        c.execute("select rev from org for update").fetchone()["rev"] == base,
        "Версия изменилась",
        412,
    )
    from .contracts import validate_versions

    diff = validate(c, items)
    validate_versions(c, diff)
    if not diff:
        return {"count": 0}
    from .edits import snapshot

    id = c.execute(
        "insert into changes(base,author,body,baseline) values(%s,%s,%s,%s) returning id",
        (base, who(user), Jsonb(diff), Jsonb(snapshot(c, diff))),
    ).fetchone()["id"]
    event(c, user, "draft", id)
    return {"id": id, "count": len(diff)}


def advance(c, user, id, action, match=None):
    from .identity import lock_current_role

    lock_current_role(c, user)
    row = c.execute("select * from changes where id=%s for update", (id,)).fetchone()
    require(row, "Нет проекта", 404)
    from .contracts import capture, signature, touched, validate_versions

    digest = signature(row)
    if match is not None:
        require(match == f'"{row["edit_no"]}"', "Состав проекта изменился", 412)
    status = row["status"]
    votes = row["votes"]
    if action == "submit":
        require(user == "analyst" and who(user) == row["author"] and status == "draft")
        c.execute("update changes set signed_digest=%s where id=%s", (digest, id))
        status = "in_review"
    elif action in ("review", "reject", "return"):
        require(
            user in ("sender", "receiver")
            and who(user) != row["author"]
            and user not in votes
            and status == "in_review"
        )
        require(row["signed_digest"] == digest, "Состав изменился", 409)
        if action == "review":
            signed = c.execute(
                "insert into signatures values(%s,%s,%s,%s) on conflict do nothing returning role",
                (id, str(user), who(user), digest),
            ).fetchone()
            require(signed, "Нужен другой согласующий", 409)
        else:
            c.execute("delete from signatures where change_id=%s", (id,))
        votes.append(str(user))
        if action != "review":
            status, votes = ("draft" if action == "return" else "rejected"), []
        elif len(votes) == 2:
            status = "approved"
    elif action == "publish":
        require(user == "architect" and who(user) != row["author"])
        if status == "published" and (row.get("registry_action") or {}).get("targets"):
            require(
                row["signed_digest"] == digest
                and c.execute(
                    "select 1 from events where actor=%s and action='publish' and detail=%s limit 1",
                    (who(user), Jsonb(id)),
                ).fetchone(),
                "Проект уже опубликован другим архитектором",
                409,
            )
            return {"status": status}
        require(
            status == "approved" and set(votes) == {"sender", "receiver"},
            "Нет согласований",
            409,
        )
        require(row["signed_digest"] == digest, "Состав изменился", 409)
        if hasattr(user, "actor"):
            reviewers = c.execute(
                """select s.role from signatures s join principals p on s.signer=p.id::text
               where s.change_id=%s and s.digest=%s and p.enabled and p.role=s.role and s.signer<>%s
               and p.issuer=(select issuer from principals where id::text=%s) for share of p""",
                (id, digest, who(user), who(user)),
            ).fetchall()
            require(
                {r["role"] for r in reviewers} == {"sender", "receiver"},
                "Требуется повторное согласование",
                409,
            )
        rev = c.execute(
            "update org set rev=rev+1 where rev=%s returning rev", (row["base"],)
        ).fetchone()
        require(rev, "Нужна повторная сверка", 409)
        from .peer import verify_publication

        verify_publication(c, row)
        from .systems import check_owner_assignment

        for index, (kind, data) in enumerate(row["body"]):
            if kind == "systems":
                baseline = row["baseline"]
                check_owner_assignment(
                    c, data, baseline[index] if baseline else None, 409
                )
        from .registry_actions import prepare_publication

        withdrawn = prepare_publication(c, row)
        versions = validate_versions(c, row["body"])
        affected = touched(c, row["body"]) | withdrawn
        if row["removed_fields"]:
            affected.update(
                r["flow"]
                for r in c.execute(
                    "delete from fields where id=any(%s) returning flow",
                    (row["removed_fields"],),
                ).fetchall()
            )
        for k in tables:
            records = []
            for t, d in row["body"]:
                if k == t:
                    if k == "aliases":
                        from .alias_ledger import publish as publish_alias

                        publish_alias(c, d, rev["rev"], id, user)
                        continue
                    if k == "systems":
                        d = {
                            key: value
                            for key, value in d.items()
                            if key != "attestation_request"
                        }
                    records.append(d)
            if records:
                c.execute(
                    f"""insert into {k}(id,data)
                    select x->>'external_id',x from jsonb_array_elements(%s::jsonb) x
                    on conflict(id) do update set data=excluded.data""",
                    (Jsonb(records),),
                )
        c.execute(
            "update changes set rev=%s,published_at=now() where id=%s", (rev["rev"], id)
        )
        from .imports import publish

        publish(c, id, rev["rev"])
        from .attestation import complete

        complete(c, id, rev["rev"])
        capture(c, versions, affected | touched(c, row["body"]), rev["rev"])
        from .access import invalidate

        invalidate(c)
        status = "published"
    else:
        raise HTTPException(404)
    c.execute(
        "update changes set status=%s,votes=%s,edit_no=edit_no+1 where id=%s",
        (status, votes, id),
    )
    if status in ("published", "rejected"):
        c.execute(
            "update proposals set status=%s where change_id=%s",
            ("published" if status == "published" else "reject", id),
        )
    event(c, user, action, id)
    return {"status": status}
