import csv
import json
import os
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, Header
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import (
    access,
    alias_ledger,
    assignments,
    assistant,
    attestation,
    comments,
    compatibility,
    contracts,
    diagram,
    discovery,
    documents,
    edits,
    errors,
    expenses,
    feeds,
    finance_import,
    graph,
    identity,
    imports,
    jobs,
    landscape,
    licenses,
    lineage,
    monitoring,
    onboarding,
    operations,
    peer,
    portfolio,
    principal_admin,
    processes,
    quality,
    registry_actions,
    scenarios,
    specifications,
    systems,
    topology,
    views,
)
from . import catalog as registry
from .core import (
    Jsonb,
    advance,
    catalog,
    columns,
    draft,
    parse,
    require,
    roles,
    tx,
    visible,
    who,
)

app = FastAPI(title="EzArch")
identity.register(app)
errors.register(app)
api = APIRouter(prefix="/api/v1", responses=errors.responses)
User = Depends(identity.role)


def db():
    with tx() as c:
        yield c


DB = Depends(db, scope="function")


@api.get("/ready")
def ready(c=DB):
    return c.execute(
        "select 1 as ok from org right join (select 1) a on true"
    ).fetchone()


def seed(c, dataset="north", include_routes=False):
    require(identity.DEMO, "В защищённом режиме демоданные запрещены")
    require(dataset in ("north", "publication", "enterprise"), "Неизвестный набор", 422)
    c.execute("lock table org in exclusive mode")
    north = dataset in ("north", "enterprise")
    folder = Path("fixtures") if north else Path("fixtures/publication")
    files = {
        k + ".csv": (folder / (k + ".csv")).read_text(encoding="utf-8") for k in columns
    }
    if dataset == "enterprise":
        for key in ("systems", "flows", "fields"):
            file = key + ".csv"
            extension = Path("fixtures/enterprise", file).read_text(encoding="utf-8")
            if os.getenv("EZ_FACTORY_DEMO") == "1":
                extra = Path("fixtures/factory", file).read_text(encoding="utf-8")
                extension = extension.rstrip() + "\n" + extra.partition("\n")[2]
            source_header, _, source_rows = files[file].lstrip("\ufeff").partition("\n")
            header, _, extra_rows = extension.partition("\n")
            # The systems fixture contains separate finance data. Its extra
            # column is ignored by master import and left empty on new rows.
            if key == "systems":
                require(
                    source_header.rstrip() == header + ",plan_rub_2026",
                    "Неверная схема демоинвентаря",
                    500,
                )
                extra_rows = "".join(line + ",\n" for line in extra_rows.splitlines())
            else:
                require(
                    source_header.rstrip() == header,
                    "Неверная схема демоинвентаря",
                    500,
                )
            files[file] = (
                source_header.rstrip() + "\n" + source_rows.rstrip() + "\n" + extra_rows
            )
    items = parse(files)
    if dataset == "enterprise" and os.getenv("EZ_FACTORY_DEMO") == "1":
        with Path("fixtures/factory/ownership.csv").open(encoding="utf-8") as file:
            owners = {item["external_id"]: item for item in csv.DictReader(file)}
        for kind, card in items:
            if kind == "systems":
                profile = owners.pop(card["external_id"])
                require(
                    profile["criticality"] in ("", "low", "medium", "high"),
                    "Проверьте критичность",
                    422,
                )
                card.update(profile)
        require(not owners, "Неизвестный код в демопрофиле", 422)
    existing = c.execute("select * from org").fetchone()
    if existing:
        if not existing["dataset"]:
            # Allow the original four-file onboarding scenario, but never mix datasets.
            first = c.execute("select body from changes where rev=1").fetchone()
            expected = sorted(items, key=lambda pair: (pair[0], pair[1]["external_id"]))
            original = (
                sorted(
                    first["body"], key=lambda pair: (pair[0], pair[1]["external_id"])
                )
                if first
                else []
            )
            require(original == expected, "Нужна отдельная чистая база для демо", 409)
            c.execute("update org set dataset=%s", (dataset,))
        else:
            require(
                existing["dataset"] == dataset,
                "Смена набора требует отдельной базы",
                409,
            )
    else:
        c.execute(
            "insert into org(id,name,domain,dataset) values(1,%s,'Продажи',%s)",
            (
                {
                    "north": "Север",
                    "enterprise": "Север · Enterprise",
                    "publication": "Публикация цен",
                }[dataset],
                dataset,
            ),
        )
        i = draft(c, "analyst", items, 0)["id"]
        imports.attach(
            c,
            i,
            "demo-register",
            items,
            [{**r, "previous": None} for r in imports.extract(files)["rows"]],
        )
        for user, action in zip(
            ["analyst", "sender", "receiver", "architect"],
            ["submit", "review", "review", "publish"],
        ):
            advance(c, user, i, action)
    if existing:
        initial = c.execute("select id,body from changes where rev=1").fetchone()
        if (
            initial
            and not c.execute(
                "select 1 from import_evidence where change_id=%s", (initial["id"],)
            ).fetchone()
        ):
            parsed = imports.extract(files)
            original = {(k, d["external_id"]): d for k, d in initial["body"]}
            if all(original.get((k, d["external_id"])) == d for k, d in items):
                imports.attach(
                    c,
                    initial["id"],
                    "demo-register",
                    items,
                    [{**r, "previous": None} for r in parsed["rows"]],
                )
                imports.publish(c, initial["id"], 1)
    if north:
        assignments.seed(c)
        portfolio.seed(c)
        monitoring.seed(c)
        operations.seed(c)
        if dataset == "enterprise":
            processes.seed(c)
        if include_routes:
            discovery.sync(
                c, "routes", json.loads(Path("fixtures/routes.json").read_text())
            )


class Setup(BaseModel):
    name: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    demo: bool = False
    include_routes: bool = False
    dataset: Literal["north", "publication", "enterprise"] = "north"


@api.post("/setup")
def setup(body: Setup, user=User, c=DB):
    require(user == "analyst")
    c.execute("lock table org in exclusive mode")
    require(not c.execute("select 1 from org").fetchone(), "Уже настроено", 409)
    if body.demo:
        require(identity.DEMO)
        seed(c, body.dataset, body.include_routes)
    else:
        c.execute(
            "insert into org(id,name,domain) values(1,%s,%s)", (body.name, body.domain)
        )
    return True


@api.get("/state")
def state(user=User, c=DB):
    if user in ("auditor", "sales_reader"):
        c.execute("select rev from org for share")
    if user == "auditor":
        c.execute("select version from audit_scope for share")
    data = catalog(c, user)
    large = len(data["systems"]) > 80 or len(data["flows"]) >= 150
    if large:
        hub = c.execute(
            f"""select id from (select sender id from {visible(user, "flows")} union all select receiver from {visible(user, "flows")}) t group by id order by count(*) desc,id limit 1"""
        ).fetchone()
        data["hub"] = hub["id"] if hub else data["systems"][0]["external_id"]
    admin = user in roles[1:5]
    if not admin and user != "auditor":
        data.update(fields=[], mapping=[])
    return dict(
        **data,
        access_version=access.scope_version(c, user),
        org=c.execute("select * from org").fetchone(),
        changes=c.execute("select * from changes order by id desc limit 50").fetchall()
        if admin
        else [],
        events=c.execute("select * from events order by id desc limit 100").fetchall()
        if admin
        else [],
    )


@api.post("/changes")
def create(kind: str, base: int, record: dict[str, str], user=User, c=DB):
    require(
        kind in columns and set(record) <= set(columns[kind].split()),
        "Неверные поля",
        422,
    )
    return draft(c, user, [[kind, record]], base)


@api.post("/changes/{id}/{action}")
def step(
    id: int, action: str, if_match: str | None = Header(default=None), user=User, c=DB
):
    return advance(c, user, id, action, if_match)


@api.get("/templates")
def templates(user=User):
    from fastapi.responses import Response

    from .sheets import template

    require(user == "analyst")
    return Response(
        template(columns),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@api.post("/imports")
def upload(
    body: imports.Files,
    idempotency_key: str | None = Header(default=None),
    user=User,
    c=DB,
):
    require(user == "analyst")
    imports.require_file_size(body.files)
    require(
        not any("\x00" in raw for raw in body.files.values()),
        "Недопустимый символ в файле",
        422,
    )
    return jobs.enqueue(c, user, "import", body.model_dump(), idempotency_key)


@api.get("/jobs/{id}")
@api.post("/imports/{id}/preview")
def job(id: int, user=User, c=DB):
    row = c.execute(
        "select id,status,result,kind from jobs where id=%s and actor=%s",
        (id, who(user)),
    ).fetchone()
    require(row, "Загрузка не найдена", 404)
    kind = row.pop("kind")
    if kind == "assistant" and row["status"] == "done":
        require(
            row["result"].get("scope") == str(user)
            and (
                row["result"].get("tool") in assistant.tools(user)
                or (
                    row["result"].get("tool") == ""
                    and row["result"].get("outcome") in ("clarify", "no_data")
                    and row["result"].get("facts") == []
                )
            )
        )
        if row["result"]["tool"] == "search_processes":
            processes.check_reader(c, user)
        if row["result"]["tool"] in assistant.financial_tools:
            current = c.execute("select version from finance_clock").fetchone()[
                "version"
            ]
            if row["result"].get("finance_version") != current:
                return {
                    "id": id,
                    "status": "cancelled",
                    "result": {
                        "error": "Финансовые данные изменились. Повторите расчёт."
                    },
                }
    if kind == "import":
        require(user == "analyst")
        if row["status"] == "done":
            receipt = c.execute(
                """select a.answer->'id' project_id from applied a
                where a.actor=%s and a.key=%s and a.body->0=to_jsonb(%s::bigint)""",
                (who(user), f"job-{id}", id),
            ).fetchone()
            if receipt and receipt["project_id"]:
                row["project_id"] = receipt["project_id"]
    return row


@api.post("/imports/{id}/apply")
def apply(
    id: int,
    base: int,
    selected: list[int],
    idempotency_key: str = Header(),
    user=User,
    c=DB,
):
    require(user == "analyst")
    identity.lock_current_role(c, user)
    c.execute("select rev from org for update")
    body = [id, base, selected]
    saved = c.execute(
        "select * from applied where actor=%s and key=%s", (who(user), idempotency_key)
    ).fetchone()
    if saved:
        require(body == saved["body"], "Ключ использован", 409)
        return saved["answer"]
    result = job(id, user, c)["result"]
    require(
        result
        and result.get("base") == base
        and all(0 <= i < len(result["items"]) for i in selected),
        "Проверьте выбор",
        422,
    )
    require(
        len(selected) == len(set(selected)) and selected and idempotency_key.strip(),
        "Выберите неповторяющиеся строки и укажите ключ",
        422,
    )
    items = [result["items"][i] for i in selected]
    answer = draft(c, user, items, base)
    if answer.get("id") and result.get("evidence"):
        imports.attach(
            c,
            answer["id"],
            result["namespace"],
            items,
            [result["evidence"][i] for i in selected],
            id,
        )
    c.execute(
        "insert into applied values(%s,%s,%s,%s)",
        (who(user), idempotency_key, Jsonb(body), Jsonb(answer)),
    )
    return answer


topology.register(api, User, DB)
lineage.register(api, User, DB)
graph.register(api, User, DB)
discovery.register(api, User, DB)
portfolio.register(api, User, DB)
landscape.register(api, User, DB)
monitoring.register(api, User, DB)
assistant.register(api, User, DB)
contracts.register(api, User, DB)
compatibility.register(api, User, DB)
jobs.register(api, User, DB)
feeds.register(api, User, DB)
expenses.register(api, User, DB)
specifications.register(api, User, DB)
systems.register(api, User, DB)
access.register(api, User, DB)
principal_admin.register(api, User, DB)
alias_ledger.register(api, User, DB)
attestation.register(api, User, DB)
licenses.register(api, User, DB)
scenarios.register(api, User, DB)
documents.register(api, User, DB)
diagram.register(api, User, DB)
views.register(api, User, DB)
registry.register(api, User, DB)
assignments.register(api, User, DB)
operations.register(api, User, DB)
imports.register(api, User, DB)
edits.register(api, User, DB)
comments.register(api, User, DB)
finance_import.register(api, User, DB)
peer.register(api, User, DB)
onboarding.register(api, User, DB)
quality.register(api, User, DB)
registry_actions.register(api, User, DB)
processes.register(api, User, DB)
app.include_router(api)


class SPA(StaticFiles):
    async def get_response(self, path, scope):
        from starlette.exceptions import HTTPException

        try:
            return await super().get_response(path, scope)
        except HTTPException as e:
            if e.status_code != 404 or path.startswith("api/"):
                raise
            return await super().get_response("index.html", scope)


if Path("apps/web/dist").exists():
    app.mount("/", SPA(directory="apps/web/dist", html=True))
