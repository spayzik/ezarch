from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import invoice_reconciliation
from .core import Jsonb, event, require, who
from .discovery import digest
from .initiatives import allowed_domains, finance_read, global_finance, registry

Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Units = Annotated[int, Field(ge=0, le=9999999)]
Label = Annotated[str, Field(min_length=1, max_length=96)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    system: Label
    contract: Label
    publisher: Label
    integrator: Label | None = None
    metric: Literal["named", "concurrent", "server"]
    metric_unit: Label | None = None
    can_reduce: bool | None = None
    permission_source: Label | None = None
    window_start: date | None = None
    notice_days: int | None = Field(default=None, ge=0, le=3650)
    included_in_plan: bool = False
    paid_seats: Units
    min_seats: Units | None = None
    reserved_seats: Units | None = None
    annual_unit_price_rub: Money
    monthly_unit_prices: list[Money] | None = Field(
        default=None, min_length=12, max_length=12
    )

    @model_validator(mode="after")
    def check_schedule(self):
        if (
            self.monthly_unit_prices
            and sum(self.monthly_unit_prices) != self.annual_unit_price_rub
        ):
            raise ValueError(
                "Сумма ежемесячных тарифов должна совпадать с годовой ставкой"
            )
        return self

    as_of: date
    review_by: date
    renewal: date
    coverage: Literal["complete", "partial", "unknown"]
    active_unique_90d: Units | None = None
    peak: Units | None = None
    deployed_units: Units | None = None


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    contract: Label
    reference: Label
    document: Label
    transition: Money


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    contract: Label
    expected: Label
    can_reduce: bool
    source: Label
    renewal: date | None = None
    review_by: date | None = None
    notice_days: int | None = Field(default=None, ge=0, le=3650)
    window_start: date | None = None
    reserved_seats: Units | None = None
    min_seats: Units | None = None


class ContractFile(BaseModel):
    source: Label
    records: list[Contract] = Field(min_length=1, max_length=500)


def stored_terms(raw):
    # R10 serialized omitted booleans as true. Keep raw JSON intact.
    t = raw.copy()
    if t.get("can_reduce") is True and not (
        t.get("permission_source") or t.get("permission_explicit")
    ):
        t["can_reduce"] = None
    t.setdefault("can_reduce", None)
    return t


def evaluate(t, minimum=None):
    if t.get("can_reduce") is None:
        return None, "Условия сокращения неизвестны"
    metric = t.get("metric")
    key = {
        "named": "active_unique_90d",
        "concurrent": "peak",
        "server": "deployed_units",
    }.get(metric)
    used = t.get(key)
    paid = t["paid_seats"]
    unit = Decimal(str(t["annual_unit_price_rub"]))
    unused = (
        max(0, paid - used)
        if used is not None and t.get("coverage") == "complete"
        else None
    )
    seats = 0
    reason = ""
    if t["can_reduce"] is False:
        reason = "Сокращение запрещено"
    elif unused is None or (metric == "server" and not t.get("metric_unit")):
        return None, "Неполное наблюдение или неизвестная единица измерения"
    elif t.get("reserved_seats") is None or t.get("min_seats") is None:
        return None, "Не подтверждён резерв или минимальный пакет"
    elif not all(t.get(k) for k in ("as_of", "renewal", "review_by")):
        return None, "Не указаны дата продления или срок решения"
    else:
        snapshot = date.fromisoformat(str(t["as_of"]))
        expires = date.fromisoformat(str(t["renewal"]))
        deadline = min(
            date.fromisoformat(str(t["review_by"])),
            expires - timedelta(days=t.get("notice_days") or 0),
        )
        start = (
            date.fromisoformat(str(t["window_start"]))
            if t.get("window_start")
            else snapshot
        )
        floor = t["min_seats"] if minimum is None else minimum
        require(0 <= floor <= paid, "Проверьте минимум", 422)
        if deadline < snapshot:
            reason = "На дату среза срок уведомления прошёл"
        elif snapshot < start:
            reason = "На дату среза окно сокращения ещё не открыто"
        else:
            seats = max(
                0, min(unused - t["reserved_seats"], paid - max(floor, t["min_seats"]))
            )
    gross = unused * unit if unused is not None else None
    return {
        "used": used,
        "inactive": unused,
        "gross": gross,
        "seats": seats,
        "potential": seats * unit,
        "exact_potential": str(seats * unit),
        "exact_gross": str(gross) if gross is not None else None,
        "confirmed": t.get("confirmed_savings_rub", 0),
    }, reason


def estimate(t, minimum=None):
    return evaluate(t, minimum)[0]


# Both proof creation and later revalidation check the complete invoice set.
# A later actual line can invalidate what looked like the final annual payment.
OTHER_INVOICE = """exists(
  select 1 from expenses extra join allocations part using(period,kind,reference)
  where extra.period=a.period and extra.kind='actual' and extra.category='license'
    and part.system=l.system and extra.reference<>a.reference
    and (extra.contract=l.contract or (extra.contract is null and (
        exists(select 1 from expense_contract_allocations x
            where (x.period,x.kind,x.reference)=(extra.period,extra.kind,extra.reference)
            and x.contract=l.contract)
        or not exists(select 1 from expense_contract_allocations x
            where (x.period,x.kind,x.reference)=(extra.period,extra.kind,extra.reference))
    )))
)"""


def contracts(c, period, domain="", user=None, apply_registry=True):
    domains = allowed_domains(c, user)
    rows = c.execute(
        f"""select l.terms,nullif(trim(s.data->>'owner_group'),'') owner,p.net,p.reference,p.document,p.baseline,p.paid,p.transition,
            (a.share<>100 or e.category<>'license' or p.paid<>a.amount or
               p.system<>l.system or e.contract<>l.contract or
               (e.contract is null and exists(
                 select 1 from licenses alternative where alternative.system=l.system
                   and alternative.contract<>l.contract and left(alternative.terms->>'as_of',4)=p.period::text
               )) or {OTHER_INVOICE}) is true as incomplete
       from licenses l join systems s on s.id=l.system
       left join saving_proofs p on p.contract=l.contract and p.period=%s
       left join allocations a on a.system=p.system and a.period=p.period and a.kind=p.kind and a.reference=p.reference
       left join expenses e on e.period=p.period and e.kind=p.kind and e.reference=p.reference
       where left(l.terms->>'as_of',4)=%s and (%s='' or s.data->>'domain'=%s) and (%s::text[] is null or s.data->>'domain'=any(%s))
       order by l.terms->>'review_by',l.contract""",
        (period, str(period), domain, domain, domains, domains),
    ).fetchall()
    blocked = {}
    if apply_registry:
        for i in registry(c, period, domain, user):
            if i["contract"] and i["status"] != "rejected":
                if i["conflict"]:
                    blocked[i["contract"]] = "Конфликт инициатив"
                elif i["status"] == "approved":
                    blocked[i["contract"]] = "Учтено в утверждённом плане"
    active = {
        x["contract"]: x
        for x in c.execute(
            """select id,contract,evidence from invoice_reconciliations
            where period=%s and cancellation is null and contract=any(%s)""",
            (period, [r["terms"]["contract"] for r in rows]),
        ).fetchall()
    }
    for r in rows:
        invoice_reconciliation.augment(c, r, active, period)
        r["version"] = digest(r["terms"])
        t = r["terms"] = stored_terms(r["terms"])
        limit, reason = evaluate(t)
        r["reason"] = reason
        r["blocked"] = bool(reason)
        r["needs_review"] = limit is None or (
            r["net"] is not None
            and (
                limit is None
                or r["baseline"] - r["paid"] > limit["potential"]
                or r["incomplete"]
            )
        )
        if r["net"] is not None and r["needs_review"]:
            r["reason"] = "Повторно сверьте первичный документ и условия"

        t["confirmed_savings_rub"] = (
            max(Decimal(0), r["net"] or 0) if not r["needs_review"] else Decimal(0)
        )
        r["estimate"] = estimate(t)
        if t["contract"] in blocked and r["net"] is None:
            r["reason"] = blocked[t["contract"]]
            r["blocked"] = True
            if r["estimate"]:
                r["estimate"].update(seats=0, potential=0, exact_potential="0")
        r["remaining_potential"] = (
            r["estimate"]["exact_potential"]
            if r["estimate"] and r["net"] is None
            else ("0" if r["net"] is not None and not r["needs_review"] else None)
        )

        month = (r.get("reconciliation") or {}).get("through_month")
        if month and not r["needs_review"]:
            potential = r["estimate"]["potential"]
            r["remaining_potential"] = str(
                Decimal(0)
                if t["contract"] in blocked
                else potential
                - invoice_reconciliation.elapsed_amount(
                    t,
                    r["estimate"]["seats"],
                    month,
                    r["reconciliation"].get("through_day"),
                )
            )
        r["exact"] = {
            key: str(r[key]) if r[key] is not None else None
            for key in ("net", "baseline", "paid", "transition")
        }
        r["exact"]["confirmed"] = str(t["confirmed_savings_rub"])
    return rows


def serialize(data):
    terms = data.model_dump(mode="json")
    if not terms.get("monthly_unit_prices"):
        terms.pop("monthly_unit_prices", None)
    terms["permission_explicit"] = data.can_reduce is not None
    return terms


def register(api, User, DB):
    invoice_reconciliation.register(api, User, DB)

    @api.get("/licenses")
    def list_licenses(period: int = 2026, domain: str = "", user=User, c=DB):
        finance_read(c, user)
        return contracts(c, period, domain, user=user)

    @api.post("/licenses/import")
    def import_contracts(data: ContractFile, user=User, c=DB):
        global_finance(c, user)
        c.execute("lock table costs in share row exclusive mode")
        created = 0
        for record in data.records:
            item = record.model_copy(update={"permission_source": data.source})
            existing = c.execute(
                "select terms from licenses where contract=%s", (item.contract,)
            ).fetchone()
            if existing:
                require(
                    existing["terms"] == serialize(item),
                    "Конфликт существующего договора. Сверьте условия",
                    409,
                )
                continue
            register_contract(item, user, c)
            created += 1
        return {"created": created}

    @api.post("/licenses/review")
    def review(data: Review, user=User, c=DB):
        global_finance(c, user)
        c.execute("lock table costs in share row exclusive mode")
        row = c.execute(
            "select terms from licenses where contract=%s for update", (data.contract,)
        ).fetchone()
        require(row, "Договор недоступен", 404)
        old = row["terms"]
        require(
            digest(old) == data.expected, "Условия изменились. Повторите сверку", 409
        )
        t = {
            **old,
            **data.model_dump(
                mode="json", exclude_none=True, exclude={"expected", "source"}
            ),
            "permission_explicit": True,
            "permission_source": data.source,
        }
        require(
            t.get("min_seats", 0) is None or t["min_seats"] <= t["paid_seats"],
            "Проверьте минимум",
            422,
        )
        require(
            not t.get("reserved_seats") or t["reserved_seats"] <= t["paid_seats"],
            "Проверьте резерв",
            422,
        )
        require(
            not t.get("renewal")
            or (
                t["as_of"] <= t["renewal"]
                and t["review_by"] <= t["renewal"]
                and (t.get("window_start") or "") <= t["renewal"]
            ),
            "Проверьте даты",
            422,
        )
        require(t != old, "Нет изменений", 409)
        require(
            not c.execute(
                "select 1 from initiatives where contract=%s and status='approved'",
                (data.contract,),
            ).fetchone(),
            "Сначала пересмотрите утверждённую инициативу",
            409,
        )
        c.execute(
            "insert into license_reviews(contract,actor,before,after,source) values(%s,%s,%s,%s,%s)",
            (data.contract, who(user), Jsonb(old), Jsonb(t), data.source),
        )
        c.execute(
            "update licenses set terms=%s where contract=%s", (Jsonb(t), data.contract)
        )
        event(c, user, "license_reviewed", {})
        return {"estimate": estimate(t), "version": digest(t)}

    @api.post("/licenses")
    def register_contract(data: Contract, user=User, c=DB):
        global_finance(c, user)
        require(
            2000 <= data.as_of.year <= 2100
            and data.as_of <= data.renewal
            and data.review_by <= data.renewal
            and (data.min_seats or 0) <= data.paid_seats
            and (data.reserved_seats or 0) <= data.paid_seats
            and (data.window_start is None or data.window_start <= data.renewal),
            "Проверьте срок и минимальный пакет",
            422,
        )
        terms = serialize(data)
        require(
            c.execute("select 1 from systems where id=%s", (data.system,)).fetchone(),
            "Система не найдена",
            404,
        )
        c.execute("lock table costs in share row exclusive mode")
        require(
            not c.execute(
                "select 1 from licenses where lower(contract)=lower(%s)",
                (data.contract,),
            ).fetchone(),
            "Договор уже существует",
            409,
        )
        if data.included_in_plan:
            require(
                not c.execute(
                    """select 1 from expenses where period=%s and kind='plan' and not included and lower(reference)=lower(%s)""",
                    (data.as_of.year, data.contract),
                ).fetchone(),
                "Договор уже учтён отдельной статьёй",
                409,
            )
        saved = c.execute(
            "insert into licenses values(%s,%s,%s) on conflict do nothing returning contract",
            (data.system, data.contract, Jsonb(terms)),
        ).fetchone()
        require(saved, "Договор уже существует", 409)
        event(c, user, "license_recorded", {"period": data.as_of.year})
        return {"estimate": estimate(terms)}

    @api.post("/savings")
    def confirm(data: Proof, user=User, c=DB):
        global_finance(c, user)
        c.execute("lock table costs in share row exclusive mode")
        row = c.execute(
            f"""select l.terms,l.system,a.amount,a.period,a.share,e.contract,
            e.billing_start,e.primary_document,
            exists(select 1 from expense_contract_allocations x
                   where (x.period,x.kind,x.reference)=(e.period,e.kind,e.reference)) split,
            {OTHER_INVOICE} as incomplete
          from licenses l join allocations a
          on a.system=l.system and a.kind='actual' and a.period=left(l.terms->>'as_of',4)::int
          join expenses e using(period,kind,reference)
          where l.contract=%s and a.reference=%s and e.category='license'""",
            (data.contract, data.reference),
        ).fetchone()
        require(
            row, "Нужна фактическая статья лицензии за тот же период и систему", 422
        )
        require(
            not (row["billing_start"] or row["primary_document"] or row["split"]),
            "Счёт с периодом, первичным документом или долями учитывается через сверку",
            422,
        )
        t = stored_terms(row["terms"])
        require(
            not any(
                x["conflict"] and x["contract"] == data.contract
                for x in registry(c, row["period"])
            ),
            "Разрешите конфликт инициатив",
            409,
        )
        require(row["share"] == 100, "Подтвердите полной годовой статьёй договора", 422)
        if row["contract"]:
            require(
                row["contract"] == data.contract,
                "Статья относится к другому договору",
                422,
            )
        else:
            # Legacy invoices have no contract ID. Never guess between two contracts.
            n = c.execute(
                "select count(*) n from licenses where system=%s and left(terms->>'as_of',4)=%s",
                (row["system"], str(row["period"])),
            ).fetchone()["n"]
            require(n == 1, "Несколько договоров. Нужна статья с номером договора", 422)
        require(
            not row["incomplete"],
            "Найдены другие лицензионные статьи. Сверьте полный годовой факт договора",
            422,
        )
        baseline = Decimal(str(t["annual_unit_price_rub"])) * t["paid_seats"]
        net = baseline - row["amount"] - data.transition
        require(
            net > 0, "После переходных расходов положительный эффект отсутствует", 422
        )
        plan = c.execute(
            """select status,amount from initiatives where period=%s and contract=%s and status<>'rejected'""",
            (row["period"], data.contract),
        ).fetchall()
        if plan:
            require(
                len(plan) == 1 and plan[0]["status"] in ("approved", "realized"),
                "Сначала утвердите план инициативы",
                409,
            )
            require(
                net <= plan[0]["amount"],
                "Эффект превышает согласованную сумму инициативы",
                422,
            )
        limit = estimate(t)
        require(
            limit is not None and baseline - row["amount"] <= limit["potential"],
            "Проверьте полноту данных, право сокращения, сумму и минимальный пакет",
            422,
        )
        require(
            not c.execute(
                "select 1 from invoice_reconciliations where contract=%s and period=%s and cancellation is null",
                (data.contract, row["period"]),
            ).fetchone()
            and not invoice_reconciliation.document_conflict(
                c, row["period"], [data.document.lower()]
            ),
            "Договор или документ уже учтён в сверке",
            409,
        )
        require(
            not c.execute(
                """select 1 from saving_proofs where period=%s and lower(document)=lower(%s)
                  union all select 1 from initiatives where period=%s and lower(realization->>'document')=lower(%s)""",
                (row["period"], data.document, row["period"], data.document),
            ).fetchone(),
            "Документ уже учтён в периоде",
            409,
        )
        proof = c.execute(
            """insert into saving_proofs(contract,period,reference,system,document,baseline,paid,transition,actor)
          values(%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing returning net""",
            (
                data.contract,
                row["period"],
                data.reference,
                row["system"],
                data.document,
                baseline,
                row["amount"],
                data.transition,
                who(user),
            ),
        ).fetchone()
        require(proof, "Договор, статья или документ уже учтены в периоде", 409)
        c.execute(
            """update initiatives set status='realized',updated=now() where contract=%s and period=%s and status='approved'""",
            (data.contract, row["period"]),
        )
        event(c, user, "savings_documented", {"period": row["period"]})
        return proof
