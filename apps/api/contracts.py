import json
from hashlib import sha256

from .core import draft, event, require, roles, who


def signature(row):
    material = [row["base"], row["author"], row["body"], row["removed_fields"]]
    if row.get("registry_action"):
        material.append(row["registry_action"])
    return sha256(
        json.dumps(material, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def validate_versions(c, items):
    versions = {}
    paths = set()
    fields = [d for kind, d in items if kind == "fields"]
    if not fields:
        return versions
    existing = c.execute(
        """
        select id,flow,data->>'path' path from fields
        where id=any(%s) or flow=any(%s)""",
        ([d["external_id"] for d in fields], list({d["flow_id"] for d in fields})),
    ).fetchall()
    by_id = {r["id"]: r["flow"] for r in existing}
    by_path = {(r["flow"], r["path"]): r["id"] for r in existing}
    for kind, d in items:
        if kind != "fields":
            continue
        flow = d["flow_id"]
        version = d["contract_version"]
        require(
            version.strip() and versions.setdefault(flow, version) == version,
            "Укажите одну версию на поток",
            422,
        )
        key = (flow, d["path"])
        require(key not in paths, "Повтор пути поля", 422)
        paths.add(key)
        require(
            by_path.get(key, d["external_id"]) == d["external_id"],
            "Путь уже занят другим полем",
            409,
        )
        require(
            by_id.get(d["external_id"], flow) == flow,
            "Нельзя переносить ID поля между потоками",
            409,
        )
    return versions


def touched(c, items):
    ids = [d["external_id"] for k, d in items if k == "mapping"]
    return (
        {
            r["flow"]
            for r in c.execute(
                "select distinct flow from fields f join mapping m on f.id in (m.src,m.dst) where m.id=any(%s)",
                (ids,),
            )
        }
        if ids
        else set()
    )


def capture(c, versions, affected, revision):
    for flow, version in versions.items():
        c.execute(
            "update fields set data=data || jsonb_build_object('contract_version',%s::text) where flow=%s",
            (version, flow),
        )
    targets = affected | set(versions)
    if targets:
        linked = c.execute(
            "select distinct origin,destination from field_links where origin=any(%s) or destination=any(%s)",
            (list(targets), list(targets)),
        ).fetchall()
        for row in linked:
            targets.update(row.values())
        c.execute("select capture_contracts(%s,%s)", (list(targets), revision))
    c.execute("insert into outbox(revision) values(%s)", (revision,))


def register(api, User, DB):
    @api.get("/contracts")
    def versions(flow: str, revision: int = 2147483647, user=User, c=DB):
        if user == "auditor":
            return c.execute(
                "select *,array[]::text[] as votes from scoped_contracts where flow=%s and revision<=%s",
                (flow, revision),
            ).fetchall()
        require(user in roles[1:5])
        return c.execute(
            """select v.*,c.id as change_id,c.author,c.votes,c.signed_digest,c.published_at
           from contract_versions v join changes c on c.rev=v.revision
           where v.flow=%s and v.revision<=%s order by v.revision desc limit 100""",
            (flow, revision),
        ).fetchall()

    @api.post("/contracts/restore")
    def restore(flow: str, revision: int, base: int, user=User, c=DB):
        require(user == "analyst")
        require(
            c.execute("select 1 from org where rev=%s for update", (base,)).fetchone(),
            "Версия изменилась",
            412,
        )
        row = c.execute(
            "select * from contract_versions where flow=%s and revision=%s and not current_version",
            (flow, revision),
        ).fetchone()
        require(row, "Архивная версия не найдена", 404)
        retained = [f["external_id"] for f in row["fields"]]
        removed = [
            r["id"]
            for r in c.execute(
                "select id from fields where flow=%s and not(id=any(%s))",
                (flow, retained),
            )
        ]
        require(
            not c.execute(
                "select 1 from mapping where src=any(%s) or dst=any(%s)",
                (removed, removed),
            ).fetchone(),
            "Удаляемые поля участвуют в мэппинге",
            409,
        )
        result = draft(c, user, [["fields", f] for f in row["fields"]], base)
        if not result["count"] and removed:
            result["id"] = c.execute(
                "insert into changes(base,author,body) values(%s,%s,'[]') returning id",
                (base, who(user)),
            ).fetchone()["id"]
        require("id" in result, "Состав полей уже совпадает", 409)
        c.execute(
            "update changes set removed_fields=%s where id=%s", (removed, result["id"])
        )
        event(
            c,
            user,
            "restore_fields",
            {"id": result["id"], "revision": revision, "flow": flow},
        )
        return result

    @api.get("/revisions")
    def revisions(before: int = 2147483647, user=User, c=DB):
        require(user in roles[1:5])
        return c.execute(
            "select id,rev,author,votes,published_at,signed_digest from changes where rev<%s order by rev desc limit 100",
            (before,),
        ).fetchall()
