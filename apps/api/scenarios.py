from datetime import date
from decimal import ROUND_CEILING, Decimal
from typing import Literal

from pydantic import BaseModel, Field

from .core import Jsonb, event, require, who
from .discovery import digest
from .expenses import breakdown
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
    decision: Literal["study", "hold", "reject"] = "study"
    rationale: str = Field(default="", max_length=1000)
    expected: str | None = None


def compare(c, system, replacement, revision, inputs):
    # The scenario owns a snapshot. No updates to systems, contracts or flows.
    org = c.execute("select rev from org for share").fetchone()
    require(
        org and org["rev"] == revision,
        "База изменилась. Выполните сравнение заново",
        409,
    )
    ids = [system, replacement]
    systems = c.execute(
        "select id,data from systems where id=any(%s) and data->>'lifecycle' is distinct from 'archived' order by id",
        (ids,),
    ).fetchall()
    require(len(systems) == 2, "Выберите две разные действующие системы", 422)
    rows = breakdown(c, inputs.period, "plan", "")["rows"]
    costs = {x["id"]: x["amount"] for x in rows if x["id"] in ids}
    capabilities = {i: [] for i in ids}
    for x in c.execute(
        "select * from functions where system=any(%s) order by capability", (ids,)
    ):
        capabilities[x["system"]].append(x["capability"])
    routes = c.execute(
        """select f.id,f.data,count(p.id) fields,count(*) over() total
        from flows f left join fields p on p.flow=f.id
        where sender=%s or receiver=%s group by f.id order by f.id limit 150""",
        (system, system),
    ).fetchall()
    before = after = delta = None
    if all(v is not None for v in costs.values()):
        before = sum(costs.values())
        if (
            inputs.migration is not None
            and inputs.retirement is not None
            and inputs.extra_annual is not None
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
    economics = None
    if delta is not None:
        once = inputs.migration + inputs.parallel + inputs.retirement
        annual = delta + once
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
    affected = []
    for row in routes:
        f = row["data"]
        sender, receiver = (
            replacement if f[k] == system else f[k] for k in ("sender", "receiver")
        )
        affected.append(
            {
                **f,
                "fields": row["fields"],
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
    if inputs.retained:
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
        "economics": economics,
        "total": routes[0]["total"] if routes else 0,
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
        user=User,
        c=DB,
    ):
        require(user in ("director", "finance"))
        settings = inputs or Inputs()
        if save:
            c.execute("lock table costs,allocations,expenses in share mode")
            c.execute("lock table scenarios in share row exclusive mode")
        plan = compare(c, system, replacement, revision, settings)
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
