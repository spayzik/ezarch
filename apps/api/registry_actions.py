"""Reversible registry operations, published through the existing two signatures."""

from collections import defaultdict, deque
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from .contracts import validate_versions
from .core import Jsonb, columns, event, require, validate, who
from .edits import snapshot
from .identity import lock_current_role
from .imports import digest
from .systems import check_owner_assignment


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    base: int = Field(ge=0)
    operation: Literal["merge", "undo", "withdraw"]
    target: int | None = Field(default=None, gt=0)
    targets: list[PositiveInt] | None = Field(
        default=None, min_length=2, max_length=500
    )
    primary: str = ""
    others: list[str] = Field(default_factory=list, max_length=50)
    choices: dict[str, str] = Field(default_factory=dict)
    keep: list[str] = Field(default_factory=list, max_length=20000)


class Confirmation(BaseModel):
    plan: Plan
    fingerprint: str
    reason: str = Field(min_length=1, max_length=512, pattern=r"\S")


def active_groups(c):
    return c.execute("""
        select m.id,m.registry_action->>'primary' as principal,
               m.registry_action->'others' as members
        from changes m where m.status='published' and m.registry_action->>'operation'='merge'
        and not exists(select from changes u where u.status='published'
            and (u.registry_action->>'target'=m.id::text
                 or u.registry_action->'targets' @> jsonb_build_array(m.id)))
        order by m.id desc
    """).fetchall()


def merge(c, plan):
    ids = [plan.primary, *plan.others]
    require(
        plan.others and len(set(ids)) == len(ids) and all(ids) and not plan.keep,
        "Нужны разные коды систем",
        422,
    )
    for group in active_groups(c):
        require(
            not set(ids).intersection([group["principal"], *group["members"]]),
            "Сначала отмените предыдущее объединение",
            409,
        )
    cards = {
        r["id"]: r["data"]
        for r in c.execute(
            "select id,data from systems where id=any(%s) and data->>'lifecycle' is distinct from 'archived' order by id",
            (ids,),
        )
    }
    require(len(cards) == len(ids), "Проверьте коды действующих систем", 404)
    require(
        len({x["domain"] for x in cards.values()}) == 1,
        "Системы в разных доменах. Согласуйте права доступа.",
        409,
    )
    master = cards[plan.primary].copy()
    keys = sorted(set().union(*cards.values()) - {"external_id", "lifecycle"})
    require(
        set(plan.choices) <= set(keys) and set(plan.choices.values()) <= set(ids),
        "Проверьте источники свойств",
        422,
    )
    for key in keys:
        source = cards[plan.choices.get(key, plan.primary)]
        if key in source:
            master[key] = source[key]
        elif key in master:
            master[key] = None if key.endswith("_id") else ""
    check_owner_assignment(c, master, cards[plan.primary], 422)
    body = [["systems", master]] + [
        ["systems", {**cards[i], "lifecycle": "archived"}] for i in plan.others
    ]
    linked = {}
    for kind, attrs, where in [
        ("flows", ("sender", "receiver"), "sender=any(%s) or receiver=any(%s)"),
        ("fields", ("master_id",), "master=any(%s)"),
    ]:
        linked[kind] = []
        for row in c.execute(
            f"select data from {kind} where {where} order by id", (ids,) * len(attrs)
        ):
            record = row["data"]
            linked[kind].append(record["external_id"])
            updated = {
                **record,
                **{a: plan.primary for a in attrs if record[a] in plan.others},
            }
            if updated != record:
                require(
                    kind != "flows" or updated["sender"] != updated["receiver"],
                    "Объединение создаёт петлю. Сверьте поток " + record["external_id"],
                    409,
                )
                body.append([kind, updated])
    linked["mapping"] = [
        r["id"]
        for r in c.execute(
            "select id from mapping where src=any(%s) or dst=any(%s) order by id",
            (linked["fields"], linked["fields"]),
        )
    ]
    linked["aliases"] = [
        r["alias"]
        for r in c.execute(
            "select distinct alias from aliases where system_id=any(%s) order by alias",
            (ids,),
        )
    ]
    # Finance, document ACLs, instances, processes and aliases remain on the
    # original system IDs. Moving those rows would silently change their scope.
    return body, {"cards": cards, "linked": linked}


def ancestor(c, plan):
    require(
        plan.target and not plan.primary and not plan.others and not plan.choices,
        "Выберите публикацию",
        422,
    )
    row = c.execute(
        """select id,rev,body,baseline,registry_action from changes m
            where id=%s and status='published' and not exists(
                select from changes u where u.status='published'
                and (u.registry_action->>'target'=m.id::text
                 or u.registry_action->'targets' @> jsonb_build_array(m.id)))""",
        (plan.target,),
    ).fetchone()
    require(
        row and row["baseline"] and len(row["body"]) == len(row["baseline"]),
        "Нет полной исходной версии или публикация уже отменена",
        409,
    )
    return row


def undo(c, plan):
    row = ancestor(c, plan)
    action = row["registry_action"]
    require(
        action and action["operation"] == "merge" and not plan.keep,
        "Выберите объединение",
        422,
    )
    live = snapshot(c, row["body"])
    body = []
    preserved = {}
    missing = object()
    for (kind, record), prior, current in zip(
        row["body"], row["baseline"], live, strict=True
    ):
        code = record["external_id"]
        require(prior and current, "Нет прежней версии для " + code, 409)
        # Revert only values actually changed by this merge. Never silently
        # undo an unrelated edit or override a more recent conflicting value.
        restored = current.copy()
        changed = {
            key
            for key in prior.keys() | record.keys()
            if prior.get(key, missing) != record.get(key, missing)
        }
        edited = {
            key
            for key in current.keys() | record.keys()
            if current.get(key, missing) != record.get(key, missing)
        }
        require(
            not changed.intersection(edited),
            "После объединения изменена запись "
            + code
            + ". Сначала сверяйте конфликтующие свойства.",
            409,
        )
        if edited:
            preserved[kind + ":" + code] = sorted(edited)
        for key in changed:
            if key in prior:
                restored[key] = prior[key]
            else:
                restored.pop(key, None)
        body.append([kind, restored])
    report = {"primary": action["primary"], "others": action["others"]}
    if preserved:
        report["preserved_edits"] = preserved
    return body, report


def external_references(c, removed):
    # Keep objects rooted outside the import. Do not expose the identity or
    # number of restricted financial articles, documents or principals.
    for kind, source in (
        (
            "systems",
            """select system_id id from aliases union select system_id from attestations
        union select system_id from documents union select system from instances
        union select system from costs union select system from licenses union select system from functions
        union select system from initiatives union select system from allocations
        union select jsonb_object_keys(layout) from saved_views
        union select plan->>'system' from scenarios union select plan->>'replacement' from scenarios
        union select target from schedules where kind='system' union select system_code from owner_requests""",
        ),
        (
            "flows",
            """select flow id from incident_paths union select flow from operational_links
        union select flow from route_links union select flow from saved_views
        union select f->>'external_id' from scenarios cross join lateral
          jsonb_array_elements(case when jsonb_typeof(plan->'affected')='array'
              then plan->'affected' else '[]'::jsonb end) f
        union select f.id from flows f join assignments a on f.data->>'interaction_id'=a.interaction""",
        ),
    ):
        for row in c.execute(
            f"select id from ({source}) refs where id=any(%s)", (removed[kind],)
        ):
            yield kind, row["id"]
    for row in c.execute("""select distinct detail->>'kind' kind,detail->>'target' id
        from events where action='comment'"""):
        yield ("flows" if row["kind"] == "contracts" else row["kind"]), row["id"]
    if c.execute("select to_regclass('business_processes') as table_name").fetchone()[
        "table_name"
    ]:
        for kind in ("systems", "flows"):
            for row in c.execute(
                "select jsonb_array_elements_text(data->%s::text) id from business_processes",
                (kind,),
            ):
                yield kind, row["id"]
    for group in active_groups(c):
        for code in [group["principal"], *group["members"]]:
            yield "systems", code


def protect_dependencies(c, pending, held):
    """Propagate retained children to all parents, including cyclic replies."""
    removed = {kind: [i for k, i in pending if k == kind] for kind in columns}
    edges = defaultdict(list)
    queue = deque(external_references(c, removed))
    for child, attrs in {
        "mapping": {"src": "fields", "dst": "fields"},
        "fields": {"flow": "flows", "master": "systems"},
        "flows": {"sender": "systems", "receiver": "systems", "reply": "flows"},
    }.items():
        where = " or ".join(f"{key}=any(%s)" for key in attrs)
        for row in c.execute(
            f"select id,{','.join(attrs)} from {child} where {where}",
            [removed[parent] for parent in attrs.values()],
        ):
            key = (child, row["id"])
            for attr, parent in attrs.items():
                target = (parent, row[attr])
                if target in pending:
                    if key in pending:
                        edges[key].append(target)
                    else:
                        queue.append(target)
    while queue:
        key = queue.popleft()
        if key in pending:
            pending.remove(key)
            held[key] = "У объекта есть зависимость"
            queue.extend(edges[key])


def withdrawal(c, plan):
    # Old clients keep sending target. The order of multi-part histories
    # follows the published revisions, never the caller's order of IDs.
    targets = plan.targets or [plan.target]
    require(
        not plan.primary
        and not plan.others
        and not plan.choices
        and bool(plan.targets) != bool(plan.target)
        and len(targets) == len(set(targets)),
        "Выберите разные публикации одного источника",
        422,
    )
    rows = c.execute(
        """
        select id,rev,body,baseline from changes m where id=any(%s)
        and status='published' and registry_action is null and not exists(
            select 1 from changes u where u.status='published' and
            (u.registry_action->>'target'=m.id::text or
             u.registry_action->'targets' @> jsonb_build_array(m.id)))
        order by rev desc""",
        (targets,),
    ).fetchall()
    require(
        len(rows) == len(targets),
        "Нет исходной версии или публикация уже отменена",
        409,
    )
    evidence = {
        (r["change_id"], r["kind"], r["external_id"]): r
        for r in c.execute(
            """
        select e.change_id,e.kind,e.external_id,e.namespace,b.revision from import_evidence e
        left join source_bindings b using(namespace,kind,external_id)
        where e.change_id=any(%s) and e.job is not null""",
            (targets,),
        )
    }
    require(
        len({r["namespace"] for r in evidence.values()}) == 1,
        "Выберите опубликованные загрузки одного источника",
        422,
    )
    history = defaultdict(list)
    for row in rows:
        require(
            row["baseline"] and len(row["body"]) == len(row["baseline"]),
            "Нет полной исходной версии",
            409,
        )
        for (kind, record), prior in zip(row["body"], row["baseline"], strict=True):
            key = (kind, record["external_id"])
            source = evidence.get((row["id"], *key))
            require(
                kind in columns and source, "Нет основания для всей публикации", 409
            )
            history[key].append((record, prior, row["rev"], source["revision"]))
    current = snapshot(c, [(kind, stack[0][0]) for (kind, _), stack in history.items()])
    body = []
    pending = set()
    held = {}
    conflicts = {}
    keep = set(plan.keep)
    require(keep <= {":".join(k) for k in history}, "Проверьте исключения", 422)
    # Detect even a later edit which restored the original bytes (ABA).
    newer = {}
    if plan.targets:
        newer = {
            (r["kind"], r["id"]): r["revision"]
            for r in c.execute(
                """
            select item->>0 kind,item->1->>'external_id' id,max(rev) revision
            from changes m cross join lateral jsonb_array_elements(m.body) item
            where status='published' and rev>%s and not (id=any(%s))
            group by 1,2""",
                (rows[-1]["rev"], targets),
            )
        }
    for (key, stack), live in zip(history.items(), current, strict=True):
        kind, code = key
        label = kind + ":" + code
        record, _, rev, binding = stack[0]
        prior = stack[-1][1]
        if label in keep:
            held[key] = "Оставить по выбору"
        elif not live or binding != rev or live != record or newer.get(key, 0) > rev:
            held[key] = "Последующая правка или другая загрузка"
        elif newer.get(key, 0) > stack[-1][2] or any(
            a[1] != b[0] for a, b in pairwise(stack)
        ):
            conflicts[label] = "Между загрузками есть другое изменение"
            held[key] = conflicts[label]
        elif prior and kind == "systems" and prior.get("domain") != live.get("domain"):
            conflicts[label] = "Смена домена может изменить права"
            held[key] = conflicts[label]
        elif prior:
            body.append([kind, prior.copy()])
        else:
            pending.add(key)
    protect_dependencies(c, pending, held)
    # Relational FKs protect live parents, but the restored payload may
    # additionally point to a planned removal. Keep those ancestors too.
    references = {
        "flow_id": "flows",
        "master_id": "systems",
        "sender": "systems",
        "receiver": "systems",
        "reply_to": "flows",
        "source_field": "fields",
        "target_field": "fields",
    }
    restored_parents = {
        (parent, d[attr])
        for _, d in body
        for attr, parent in references.items()
        if d.get(attr)
    } & pending
    if restored_parents:
        for key in restored_parents:
            pending.remove(key)
            held[key] = "Нужен для восстановления прежней версии"
        protect_dependencies(c, pending, held)
    # capture() propagates a contract version to all its fields. Never
    # overwrite later or independently imported siblings by that side effect.
    versions = {d["flow_id"]: d["contract_version"] for k, d in body if k == "fields"}
    restored = {d["external_id"] for k, d in body if k == "fields"}
    if versions:
        for sibling in c.execute(
            "select id,flow,data->>'contract_version' as version from fields where flow=any(%s)",
            (list(versions),),
        ):
            require(
                sibling["id"] in restored
                or ("fields", sibling["id"]) in pending
                or sibling["version"] == versions[sibling["flow"]],
                "Версия контракта затрагивает другие поля. Исключите поток из возврата",
                409,
            )
    return body, {
        **(
            {"conflicts": conflicts, "revisions": [r["rev"] for r in rows]}
            if plan.targets
            else {}
        ),
        "withdrawn": sorted(":".join(k) for k in pending),
        "protected": {":".join(k): msg for k, msg in held.items()},
    }


def ensure_processes(c, body):
    routes = {
        d["external_id"]: {d["sender"], d["receiver"]} for k, d in body if k == "flows"
    }
    if (
        not routes
        or not c.execute("select to_regclass('business_processes') as p").fetchone()[
            "p"
        ]
    ):
        return
    for process in c.execute(
        "select data from business_processes where data->'flows' ?| %s", (list(routes),)
    ):
        data = process["data"]
        systems = set(data["systems"])
        require(
            all(routes[key] <= systems for key in data["flows"] if key in routes),
            "Сначала согласуйте новый состав систем бизнес-процесса",
            409,
        )


def evaluate(c, plan):
    require(
        not plan.targets or plan.operation == "withdraw",
        "Для цепочки выберите отмену импорта",
        422,
    )
    if plan.operation == "merge":
        require(not plan.target, "Выберите карточки", 422)
        body, report = merge(c, plan)
    elif plan.operation == "undo":
        body, report = undo(c, plan)
    else:
        body, report = withdrawal(c, plan)
    # validate() fills absent system metadata for sparse edits. A signed
    # reversal has a complete baseline, including the absence of a property.
    if plan.operation == "merge":
        diff = validate(c, body)
    else:
        validate(c, [[k, d.copy()] for k, d in body])
        diff = body
    validate_versions(c, diff)
    ensure_processes(c, diff)
    report["updates"] = [k + ":" + d["external_id"] for k, d in diff]
    # Preserve R13 single-publication fingerprints when the new field is absent.
    token = digest(
        [
            plan.model_dump(exclude={"targets"} if plan.targets is None else set()),
            report,
            diff,
        ]
    )
    return diff, {**report, "fingerprint": token}


def move_to_archive(c, table, key, values, change):
    c.execute(
        f"""
                with moved as (delete from {table} where {key}=any(%s) returning *)
                update changes set registry_archive=coalesce(registry_archive,'{{}}'::jsonb)
                    || jsonb_build_object('{table}',(select jsonb_agg(to_jsonb(moved)) from moved))
                    where id=%s""",
        (values, change),
    )


def withdraw_current(c, row, action):
    ids = {kind: [] for kind in columns}
    for key in action["withdrawn"]:
        kind, code = key.split(":", 1)
        ids[kind].append(code)
    affected = {
        x["flow"]
        for x in c.execute(
            """
        select flow from fields where id=any(%s) or id in (
          select src from mapping where id=any(%s) union select dst from mapping where id=any(%s)
        )""",
            (ids["fields"], ids["mapping"], ids["mapping"]),
        )
    }
    # Move, don't discard. Archive exact records including UID and every
    # historical contract snapshot in the same transaction as the withdrawal.
    for table, key, values in [
        ("mapping", "id", ids["mapping"]),
        ("fields", "id", ids["fields"]),
        ("contract_versions", "flow", ids["flows"]),
        ("flows", "id", ids["flows"]),
        ("systems", "id", ids["systems"]),
    ]:
        if values:
            move_to_archive(c, table, key, values, row["id"])
    # Restore the previous import fingerprint if present. Subsequent
    # manual changes and held rows retain their current source bindings.
    targets = action.get("targets") or [action["target"]]
    for kind, values in ids.items():
        updated = [d["external_id"] for k, d in row["body"] if k == kind]
        if values or updated:
            c.execute(
                """delete from source_bindings where kind=%s and external_id=any(%s)
                       and revision in (select rev from changes where id=any(%s))""",
                (kind, values + updated, targets),
            )
        if updated:
            c.execute(
                """
              insert into source_bindings(namespace,kind,external_id,checksum,revision)
              select distinct on(e.external_id) e.namespace,e.kind,e.external_id,e.checksum,m.rev
              from import_evidence e join changes m on m.id=e.change_id
              where m.status='published' and e.kind=%s and e.external_id=any(%s)
              and m.rev<(select min(prior.rev) from changes prior join import_evidence ev
                on ev.change_id=prior.id where prior.id=any(%s)
                and ev.kind=e.kind and ev.external_id=e.external_id)
              and not exists(select 1 from changes u where u.status='published' and
                (u.registry_action->>'target'=m.id::text or u.registry_action->'targets' @> jsonb_build_array(m.id)))
              order by e.external_id,m.rev desc
            """,
                (kind, updated, targets),
            )
    return affected - set(ids["flows"])


def prepare_publication(c, row):
    action = row.get("registry_action")
    if not action:
        # Ordinary edits cannot revive merged IDs or silently point new
        # integrations at a retired member of a group.
        reserved = {i for group in active_groups(c) for i in group["members"]}
        if reserved:
            for k, d in row["body"]:
                if k == "systems":
                    require(
                        d["external_id"] not in reserved,
                        "Сначала отмените объединение",
                        409,
                    )
                for key in ("master_id", "sender", "receiver", "system_id"):
                    require(
                        d.get(key) not in reserved, "Выберите основную карточку", 409
                    )
        return set()
    spec = Plan.model_validate(
        {k: v for k, v in action.items() if k in Plan.model_fields}
    )
    if c.execute("select to_regclass('business_processes') as p").fetchone()["p"]:
        c.execute("lock table business_processes in share mode")
    if spec.operation == "withdraw":
        # Re-evaluate the preview under locks, including references created
        # after signing that do not advance the architecture revision.
        c.execute("""lock table systems,flows,fields,mapping,events,owner_requests,
                     assignments,schedules,saved_views,scenarios in share row exclusive mode""")
        for kind in columns:
            ids = [
                key.split(":", 1)[1]
                for key in action["withdrawn"]
                if key.startswith(kind + ":")
            ]
            if ids:
                c.execute(
                    f"select id from {kind} where id=any(%s) order by id for update",
                    (ids,),
                ).fetchall()
    body, report = evaluate(c, spec)
    require(
        action["fingerprint"] == report["fingerprint"] and body == row["body"],
        "Зависимости изменились. Повторите предпросмотр",
        409,
    )
    if spec.operation == "withdraw":
        return withdraw_current(c, row, action)
    return set()


def register(api, User, DB):
    @api.get("/registry/actions")
    def options(code: str, user=User, c=DB):
        require(user == "analyst")
        return {
            "groups": [
                r for r in active_groups(c) if code in [r["principal"], *r["members"]]
            ],
            "imports": c.execute("""select m.id,m.rev,min(e.namespace) as source,count(*) as records
              from changes m join import_evidence e on m.id=e.change_id
              where m.status='published' and m.baseline is not null and e.job is not null
              and not exists(select from changes u where u.status='published' and (u.registry_action->>'target'=m.id::text
                 or u.registry_action->'targets' @> jsonb_build_array(m.id)))
              group by m.id order by m.rev desc""").fetchall(),
        }

    @api.post("/registry/preview")
    def preview(plan: Plan, user=User, c=DB):
        require(user == "analyst")
        require(
            c.execute(
                "select 1 from org where rev=%s for share", (plan.base,)
            ).fetchone(),
            "Реестр изменился. Обновите карточку",
            412,
        )
        return evaluate(c, plan)[1]

    @api.post("/registry/propose")
    def propose(request: Confirmation, user=User, c=DB):
        require(user == "analyst")
        lock_current_role(c, user)
        plan = request.plan
        org = c.execute("select rev from org for update").fetchone()
        if plan.targets:
            receipt = digest(request.model_dump())
            previous = c.execute(
                """
                select id from changes where author=%s and registry_action->>'receipt'=%s
                and status<>'rejected' order by id desc limit 1""",
                (who(user), receipt),
            ).fetchone()
            if previous:
                return previous
        require(
            org and org["rev"] == plan.base,
            "Реестр изменился. Обновите карточку",
            412,
        )
        body, report = evaluate(c, plan)
        require(
            request.fingerprint == report["fingerprint"], "Повторите предпросмотр", 409
        )
        require(body or report.get("withdrawn"), "Нечего менять без потери данных", 409)
        action = {
            **plan.model_dump(exclude_none=True),
            "reason": request.reason.strip(),
            "fingerprint": request.fingerprint,
            "withdrawn": report.get("withdrawn", []),
            "protected": report.get("protected", {}),
            **(
                {
                    "receipt": receipt,
                    "revisions": report["revisions"],
                    "conflicts": report["conflicts"],
                }
                if plan.targets
                else {}
            ),
            **(
                {"preserved_edits": report["preserved_edits"]}
                if report.get("preserved_edits")
                else {}
            ),
        }
        result = c.execute(
            """insert into changes(base,author,body,baseline,registry_action)
                 values(%s,%s,%s,%s,%s) returning id""",
            (
                plan.base,
                who(user),
                Jsonb(body),
                Jsonb(snapshot(c, body)),
                Jsonb(action),
            ),
        ).fetchone()
        event(
            c,
            user,
            "registry_" + plan.operation,
            {"id": result["id"], "target": plan.target, "targets": plan.targets},
        )
        return result
