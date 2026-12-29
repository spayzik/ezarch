from datetime import date
from decimal import ROUND_CEILING, Decimal
from typing import Literal

from fastapi import Query
from pydantic import BaseModel, Field

from .core import Jsonb, event, require, who
from .discovery import digest
from .expenses import breakdown
from .initiatives import allowed_domains, finance_actor, finance_snapshot
from .licenses import Money


class Inputs(BaseModel):
    period: int = Field(default=2026, ge=2000, le=2100)
    horizon: int = Field(default=3, ge=1, le=10)
    owner: str = Field(default="", max_length=96)
    due: date | None = None
    document: str = Field(default="", max_length=150)
    retained: Money = Decimal(0)
    parallel: Money = Decimal(0)
    migration: Money | None = None
    retirement: Money | None = None
    extra_annual: Money | None = None
    transfer: list[str] | None = Field(default=None, max_length=15000)
    environment: Literal["PROD", "TEST", "DEV"] | None = None
    decision: Literal["study", "hold", "reject"] = "study"
    rationale: str = Field(default="", max_length=1000)
    expected: str | None = None


def compare(c, system, replacement, revision, inputs, user=None, after_id=""):
    # The scenario owns a snapshot. No updates to systems, contracts or flows.
    org = c.execute("select rev from org for share").fetchone()
    require(
        org and org["rev"] == revision,
        "База изменилась. Выполните сравнение заново",
        409,
    )
    # Architecture publication changes the finance clock while holding the
    # organization row. Acquire those locks in the same order.
    finance_snapshot(c)
    ids = [system, replacement]
    systems = c.execute(
        "select id,data from systems where id=any(%s) and data->>'lifecycle' is distinct from 'archived' order by id",
        (ids,),
    ).fetchall()
    require(len(systems) == 2, "Выберите две разные действующие системы", 422)
    rows = breakdown(c, inputs.period, "plan", "", user=user)["rows"]
    costs = {x["id"]: x["amount"] for x in rows if x["id"] in ids}
    require(len(costs) == 2, "Нет доступного расчёта для пары систем", 404)
    covered = all(r["has_baseline"] for r in rows if r["id"] in ids)
    capabilities = {i: [] for i in ids}
    for x in c.execute(
        "select * from functions where system=any(%s) order by capability", (ids,)
    ):
        capabilities[x["system"]].append(x["capability"])
    domains = allowed_domains(c, user)
    eligible = """
        from flows f join systems src on src.id=f.sender join systems dst on dst.id=f.receiver
        where (f.sender=%s or f.receiver=%s)
        and (%s::text is null or f.data->>'environment'=%s)
        and (%s::text[] is null or (src.data->>'domain'=any(%s) and dst.data->>'domain'=any(%s)))
        """
    params = (
        system,
        system,
        inputs.environment,
        inputs.environment,
        domains,
        domains,
        domains,
    )
    total = c.execute("select count(*) n " + eligible, params).fetchone()["n"]
    routes = c.execute(
        """select f.id,f.data,(select count(*) from fields p where p.flow=f.id) fields """
        + eligible
        + " and f.id>%s order by f.id limit 151",
        (*params, after_id),
    ).fetchall()
    next_after = routes[149]["id"] if len(routes) > 150 else None
    routes = routes[:150]
    chosen = inputs.transfer
    if chosen is not None:
        require(
            chosen and len(set(chosen)) == len(chosen),
            "Укажите непустой список доступных потоков без повторов",
            422,
        )
        count = c.execute(
            "select count(*) n " + eligible + " and f.id=any(%s)",
            (*params, chosen),
        ).fetchone()["n"]
        require(count == len(chosen), "В списке есть недоступные потоки", 422)
    scoped = bool(inputs.environment)
    before = after = delta = None
    if covered and all(v is not None for v in costs.values()):
        before = sum(costs.values())
        if (
            inputs.migration is not None
            and inputs.retirement is not None
            and inputs.extra_annual is not None
            and (not scoped or total > 0)
            and (
                (chosen is None and not scoped) or "retained" in inputs.model_fields_set
            )
        ):
            after = (
                costs[replacement]
                + inputs.migration
                + inputs.retained
                + inputs.parallel
                + inputs.retirement
                + inputs.extra_annual
            )
            delta = before - after
    projection = []
    economics = None
    if delta is not None:
        once = inputs.migration + inputs.parallel + inputs.retirement
        annual = delta + once
        for year in range(1, inputs.horizon + 1):
            projection.append(
                {
                    "year": inputs.period + year - 1,
                    "keep": str(before),
                    "transfer": str(after if year == 1 else before - annual),
                    "net": str(delta if year == 1 else annual),
                    "cumulative": str(annual * year - once),
                }
            )
        economics = {
            "once": str(once),
            "annual": str(annual),
            "net": str(annual * inputs.horizon - once),
            "months": int(
                (once * 12 / annual).to_integral_value(rounding=ROUND_CEILING)
            )
            if annual > 0
            else None,
        }
    deadlines = c.execute(
        """select l.contract,l.system,l.terms->>'renewal' renewal,l.terms->>'review_by' review_by
        from licenses l join systems s on s.id=l.system where l.system=any(%s)
        and left(l.terms->>'as_of',4)=%s and (%s::text[] is null or s.data->>'domain'=any(%s))
        order by renewal,l.contract""",
        (ids, str(inputs.period), domains, domains),
    ).fetchall()
    affected = []
    processes = {}
    # Operational endpoints are independent of the visible message flow.
    # A restricted reader needs proof that both instances are in scope.
    for record in c.execute(
        """select l.flow,l.environment,l.process,l.service,l.fallback from operational_links l
        join flows f on f.id=l.flow and f.data->>'environment'=l.environment
        where l.flow=any(%s) and l.ends is null and (%s::text[] is null or exists(
          select 1 from instances provider
          join systems ps on ps.id=provider.system
          join instances consumer on consumer.id=l.consumer and consumer.environment=l.environment
          join systems cs on cs.id=consumer.system
          where provider.id=l.provider and provider.environment=l.environment
            and ps.data->>'domain'=any(%s) and cs.data->>'domain'=any(%s)
        )) order by l.id""",
        ([r["id"] for r in routes], domains, domains, domains),
    ):
        processes.setdefault(record["flow"], []).append(record)
    missing = {
        r["flow"]: r["missing"]
        for r in c.execute(
            """select f.flow,count(*) missing from fields f where f.flow=any(%s)
        and not exists(select 1 from mapping m where f.id in (m.src,m.dst))
        group by f.flow""",
            ([r["id"] for r in routes],),
        )
    }
    for row in routes:
        f = row["data"]
        move = chosen is None or row["id"] in chosen
        sender, receiver = (
            replacement if move and f[k] == system else f[k]
            for k in ("sender", "receiver")
        )
        affected.append(
            {
                **f,
                "fields": row["fields"],
                "unmapped": missing.get(row["id"], 0) if domains is None else None,
                "move": move,
                "processes": processes.get(row["id"], []),
                "rationale": (
                    "Гипотеза · после переноса обе стороны совпадут. Нужна проверка внутренней операции."
                    if sender == receiver and move
                    else "Гипотеза · проверить приём и совместимость сообщения после переноса."
                    if move
                    else "Остаётся на исходной системе. Проверить параллельную эксплуатацию."
                ),
                "next_sender": sender,
                "next_receiver": receiver,
                "internal": sender == receiver,
            }
        )
    unresolved = [
        "Подтвердить перенос пользователей и процессов",
        "Проверить срок прекращения договоров",
        "Согласовать откат и контрольный запуск",
    ]
    owners = {s["id"]: (s["data"].get("owner_group") or "").strip() for s in systems}
    for code, team in owners.items():
        if not team:
            owners[code] = "Владелец не назначен"
            unresolved.append("Назначить владельца для " + code)
    if not covered:
        unresolved.append("Нет годовой базовой суммы по одной или обеим системам")
    if scoped:
        unresolved.append(
            "В этом окружении нет доступных потоков. Эффект замены не определён."
            if not total
            else "Расчёт ограничен выбранной средой. Проверьте стоимость эксплуатации в других средах."
        )
    if scoped or chosen is not None or inputs.retained:
        unresolved.append(
            "Определить сохраняемые потоки и подтвердить остаточные расходы"
        )
    if not all(capabilities.values()):
        unresolved.append("Попросить владельцев привязать процессы и функции")
    if any(not f["fields"] for f in affected):
        unresolved.append("Есть потоки без описания полей")
    if delta is None:
        unresolved.append("Нет полного расчёта затрат")
    return {
        "system": system,
        "replacement": replacement,
        "base": revision,
        "affected": affected,
        "coverage": covered,
        "partial": scoped or chosen is not None or inputs.retained > 0,
        "economics": economics,
        "projection": projection,
        "deadlines": deadlines,
        "total": total,
        "next_after": next_after,
        "owners": owners,
        "unique": sorted(set(capabilities[system]) - set(capabilities[replacement])),
        "shared": sorted(set(capabilities[system]) & set(capabilities[replacement])),
        "costs": {k: str(v) if v is not None else None for k, v in costs.items()},
        "before": str(before) if before is not None else None,
        "after": str(after) if after is not None else None,
        "delta": str(delta) if delta is not None else None,
        "inputs": inputs.model_dump(mode="json", exclude={"expected"}),
        "unresolved": unresolved,
    }


def register(api, User, DB):
    @api.post("/impact/preview")
    def impact(
        revision: int,
        system: str,
        replacement: str,
        inputs: Inputs | None = None,
        save: bool = False,
        after: str = Query(default="", max_length=150),
        user=User,
        c=DB,
    ):
        finance_actor(c, user, write=save)
        settings = inputs or Inputs()
        require(not (save and after), "Начните сохранение с первой страницы", 422)
        if save:
            c.execute("lock table costs,allocations,expenses in share mode")
            c.execute("lock table scenarios in share row exclusive mode")
        plan = compare(
            c, system, replacement, revision, settings, user=user, after_id=after
        )
        fingerprint = digest(plan)
        if save:
            if inputs is not None:
                require(
                    settings.expected == fingerprint,
                    "Расчёт изменился. Сравните повторно",
                    409,
                )
                require(settings.rationale.strip(), "Укажите основание решения", 422)
            previous = c.execute(
                "select id from scenarios where base=%s and actor=%s and plan=%s limit 1",
                (revision, who(user), Jsonb(plan)),
            ).fetchone()
            if previous:
                return {**plan, "fingerprint": fingerprint, **previous}
            saved = c.execute(
                "insert into scenarios(base,actor,plan) values(%s,%s,%s) returning id",
                (revision, who(user), Jsonb(plan)),
            ).fetchone()
            event(c, user, "scenario", saved["id"])
            return {**plan, "fingerprint": fingerprint, **saved}
        return {**plan, "fingerprint": fingerprint}
