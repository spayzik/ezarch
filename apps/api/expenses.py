from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .core import event, require
from .initiatives import allowed_domains, global_finance


class Expense(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reference: str = Field(min_length=1, max_length=96)
    period: int = Field(ge=2000, le=2100)
    kind: Literal["plan", "actual"]
    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    currency: str = Field(pattern="^[A-Z]{3}$")
    rate: Decimal = Field(gt=0, max_digits=16, decimal_places=6)
    rated: date | None = None
    rate_source: str | None = Field(default=None, min_length=1, max_length=150)
    contract: str | None = Field(default=None, min_length=1, max_length=96)
    included: bool = False
    frequency: Literal["one_time", "recurring", "subscription"] | None = None
    attribution: Literal["direct", "indirect"] | None = None
    posted_on: date | None = None
    billing_start: date | None = None
    billing_end: date | None = None
    primary_document: (
        Annotated[str, Field(min_length=1, max_length=150, pattern=r"^[^\x00-\x1f]+$")]
        | None
    ) = None
    correction_of: Annotated[str, Field(min_length=1, max_length=96)] | None = None
    adjustment: Literal["credit", "debit"] | None = None
    contract_amounts: dict[
        str, Annotated[Decimal, Field(gt=0, max_digits=22, decimal_places=2)]
    ] = Field(default_factory=dict, max_length=100)
    category: Literal[
        "license", "support", "service", "infra", "purchase", "contractor", "shared"
    ]
    account: Literal["CAPEX", "OPEX"]
    vendor: str = Field(min_length=1, max_length=120)
    vat_percent: Decimal = Field(ge=0, le=100, decimal_places=2)
    shares: dict[str, Annotated[Decimal, Field(gt=0, le=100, decimal_places=2)]] = (
        Field(max_length=500)
    )


def split(expense):
    require(
        expense.rate == 1 if expense.currency == "RUB" else expense.rated is not None,
        "Для валюты укажите дату курса, для рубля — курс 1",
        422,
    )
    require(sum(expense.shares.values()) <= 100, "Сумма долей превышает 100%", 422)
    with localcontext() as ctx:
        ctx.prec = 48
        ctx.rounding = ROUND_HALF_UP
        net = (
            expense.amount * expense.rate * 100 / (100 + expense.vat_percent)
        ).quantize(Decimal("0.01"))
        require(net < 10**20, "Сумма превышает допустимую", 422)
        total = previous = Decimal(0)
        allocated = {}
        for system, share in sorted(expense.shares.items()):
            total += share
            current = (net * total / 100).quantize(Decimal("0.01"))
            allocated[system] = current - previous
            previous = current
        return net, allocated, net - previous


def invoice_breakdown(c, entry, allocations, remainder):
    """Resolve each contract to its published system and match exact RUB subtotals."""
    if not entry.contract_amounts:
        return {}
    require(
        not entry.contract and not remainder,
        "Для разнесения укажите договоры и распределите статью полностью",
        422,
    )
    contract_rows = c.execute(
        """select contract,system from licenses
        where contract=any(%s) and left(terms->>'as_of',4)=%s""",
        (list(entry.contract_amounts), str(entry.period)),
    ).fetchall()
    contract_systems = {row["contract"]: row["system"] for row in contract_rows}
    totals = {system: Decimal(0) for system in allocations}
    require(
        contract_systems.keys() == entry.contract_amounts.keys()
        and set(contract_systems.values()) <= totals.keys(),
        "Проверьте договоры, период и системы",
        422,
    )
    for contract, amount in entry.contract_amounts.items():
        totals[contract_systems[contract]] += amount
    require(
        totals == allocations,
        "Суммы по договорам должны точно совпадать с долями по системам",
        422,
    )
    return contract_systems


def validate_correction(c, entry, allocations, remainder):
    require(
        not entry.included and not remainder and bool(allocations) and entry.amount > 0,
        "Для корректировки распределите всю положительную сумму",
        422,
    )
    origin = c.execute(
        """select * from expenses where period=%s and kind='actual' and reference=%s
        and category='license' and not included and correction_of is null""",
        (entry.period, entry.correction_of),
    ).fetchone()
    require(
        origin
        and origin["primary_document"]
        and origin["billing_start"]
        and origin["billing_end"],
        "Для корректировки нужен исходный счёт с документом и периодом",
        422,
    )
    require(
        (
            origin["vendor"].casefold(),
            origin["currency"],
            origin["rate"],
            origin["rated"],
            origin["account"],
            origin["vat_percent"],
            origin["contract"],
            origin["billing_start"],
            origin["billing_end"],
        )
        == (
            entry.vendor.casefold(),
            entry.currency,
            entry.rate,
            entry.rated,
            entry.account,
            entry.vat_percent,
            entry.contract,
            entry.billing_start,
            entry.billing_end,
        ),
        "Корректировка должна относиться к тому же поставщику, курсу, учёту и периоду",
        422,
    )
    require(
        not entry.posted_on or entry.posted_on >= (origin["posted_on"] or origin["billing_start"]),
        "Дата корректировки раньше исходного счёта",
        422,
    )
    for field in ("frequency","attribution"):
        value = getattr(entry,field)
        require(not value or value==origin[field],"Вид расходов должен совпадать с исходным счётом",422)
        setattr(entry,field,origin[field])
    key = (entry.period, origin["reference"])
    rows = c.execute(
        """select a.system,sum(case when e.adjustment='credit' then -a.amount else a.amount end) available
        from expenses e join allocations a using(period,kind,reference)
        where e.period=%s and e.kind='actual' and (e.reference=%s or e.correction_of=%s)
        group by a.system""",
        (*key, origin["reference"]),
    ).fetchall()
    available = {r["system"]: r["available"] for r in rows}
    initial = {
        row["contract"]
        for row in c.execute(
            """select contract from expense_contract_allocations
            where period=%s and kind='actual' and reference=%s""",
            key,
        )
    }
    require(
        set(allocations) <= available.keys()
        and (
            (set(entry.contract_amounts) <= initial and bool(entry.contract_amounts))
            if initial
            else not entry.contract_amounts
        ),
        "Корректировка может затрагивать только исходные системы и договоры",
        422,
    )
    if entry.adjustment != "credit":
        return
    require(
        all(amount <= available[s] for s, amount in allocations.items()),
        "Возврат превышает доступный остаток статьи",
        422,
    )
    contracts = {
        row["contract"]: row["available"]
        for row in c.execute(
            """select a.contract,sum(case when e.adjustment='credit' then -a.amount else a.amount end) available
            from expenses e join expense_contract_allocations a using(period,kind,reference)
            where e.period=%s and e.kind='actual' and (e.reference=%s or e.correction_of=%s)
            group by a.contract""",
            (*key, origin["reference"]),
        )
    }
    require(
        all(
            amount <= contracts.get(k, 0)
            for k, amount in entry.contract_amounts.items()
        ),
        "Возврат превышает доступный остаток договора",
        422,
    )


def baseline_detail(c, period, kind, systems):
    return {
        r["system"]: r["included"]
        for r in c.execute(
            """select a.system,sum(a.amount) included from allocations a
            join expenses e using(period,kind,reference)
            where a.period=%s and a.kind=%s and e.included and a.system=any(%s)
            group by a.system""",
            (period, kind, list(systems)),
        )
    }


def register(api, User, DB):
    @api.post("/costs")
    def add(expense: Expense, user=User, c=DB):
        global_finance(c, user)
        net, amounts, remainder = split(expense)
        key = (expense.period, expense.kind, expense.reference)
        require(
            c.execute(
                "select count(*) n from systems where id=any(%s)", (list(amounts),)
            ).fetchone()["n"]
            == len(amounts),
            "Проверьте системы",
            422,
        )
        # Serialize the reference check and baseline capacity check, including
        # annual imports and registrations of contracts already inside the plan.
        c.execute("lock table costs in share row exclusive mode")
        require(
            not c.execute(
                "select 1 from expenses where period=%s and kind=%s and lower(reference)=lower(%s)",
                key,
            ).fetchone(),
            "Строка уже зарегистрирована",
            409,
        )
        metadata = bool(
            expense.primary_document
            or expense.posted_on
            or expense.billing_start
            or expense.billing_end
            or expense.adjustment
            or expense.correction_of
            or expense.contract_amounts
        )
        if metadata:
            require(
                expense.kind == "actual"
                and expense.category == "license"
                and expense.primary_document,
                "Реквизиты счёта доступны для фактической статьи лицензии",
                422,
            )
            require(
                (expense.billing_start is None and expense.billing_end is None)
                or (
                    expense.billing_start
                    and expense.billing_end
                    and expense.billing_start <= expense.billing_end
                    and expense.billing_start.year
                    == expense.billing_end.year
                    == expense.period
                ),
                "Укажите полный период счёта внутри года учёта",
                422,
            )
            posting = expense.posted_on.year if expense.posted_on else expense.period
            require(
                posting == expense.period or (expense.adjustment and expense.period < posting <= 2100),
                "В другом году можно провести только корректировку прошлых лет",
                422,
            )
            if expense.posted_on:
                require(expense.posted_on <= c.execute("select current_date today").fetchone()["today"],
                        "Дата фактической проводки не может быть в будущем",422)
            require(
                not c.execute(
                    """select 1 from expenses where lower(primary_document)=lower(%s)
                    and (period=any(%s) or extract(year from posted_on)::int=any(%s))""",
                    (expense.primary_document,[expense.period,posting],[expense.period,posting]),
                ).fetchone(),
                "Первичный документ уже связан со статьёй",
                409,
            )
        require(
            bool(expense.adjustment) == bool(expense.correction_of),
            "Для корректировки укажите вид и номер исходного счёта",
            422,
        )
        contract_systems = invoice_breakdown(c, expense, amounts, remainder)
        if expense.correction_of:
            validate_correction(c, expense, amounts, remainder)
        contract = expense.contract
        if contract:
            license_row = c.execute(
                "select system,terms from licenses where contract=%s", (contract,)
            ).fetchone()
            require(
                license_row
                and license_row["system"] in amounts
                and license_row["terms"]["as_of"][:4] == str(expense.period),
                "Проверьте договор, систему и период",
                422,
            )
        if not expense.included:
            require(
                not c.execute(
                    """select 1 from costs where period=%s and kind=%s and lower(source)=lower(%s) and system=any(%s)""",
                    (*key, list(amounts)),
                ).fetchone(),
                "Источник уже включён в базовую сумму",
                409,
            )
        if expense.included:
            require(
                sum(expense.shares.values()) == 100,
                "Для детализации годовой суммы распределите 100%",
                422,
            )
            available = {
                r["system"]: r["amount"]
                for r in c.execute(
                    "select system,amount from costs where period=%s and kind=%s and system=any(%s)",
                    (expense.period, expense.kind, list(amounts)),
                )
            }
            used = baseline_detail(c, expense.period, expense.kind, amounts)
            require(
                all(
                    system in available
                    and used.get(system, 0) + amount <= available[system]
                    for system, amount in amounts.items()
                ),
                "Детализация превышает годовую сумму системы или сумма не загружена",
                422,
            )
        elif expense.kind == "plan":
            require(
                not c.execute(
                    """select 1 from licenses where (contract=%s or lower(contract)=lower(%s)
                          or (%s='license' and %s::text is null and system=any(%s)))
                        and terms->>'included_in_plan'='true' and left(terms->>'as_of',4)=%s""",
                    (
                        contract,
                        expense.reference,
                        expense.category,
                        contract,
                        list(amounts),
                        str(expense.period),
                    ),
                ).fetchone(),
                "Договор уже включён в план",
                409,
            )
        saved = c.execute(
            """insert into expenses(period,kind,reference,amount,currency,rate,rated,category,
             vendor,account,vat_percent,rub_net,rate_source,contract,included,billing_start,billing_end,
             primary_document,correction_of,adjustment,posted_on,frequency,attribution)
             values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
          on conflict do nothing returning reference""",
            (
                *key,
                expense.amount,
                expense.currency,
                expense.rate,
                expense.rated,
                expense.category,
                expense.vendor,
                expense.account,
                expense.vat_percent,
                net,
                expense.rate_source
                or ("Ввод финансиста" if expense.currency != "RUB" else None),
                contract,
                expense.included,
                expense.billing_start,
                expense.billing_end,
                expense.primary_document,
                expense.correction_of,
                expense.adjustment,
                expense.posted_on,
                expense.frequency,
                expense.attribution,
            ),
        ).fetchone()
        require(saved, "Строка уже зарегистрирована", 409)
        for system, amount in amounts.items():
            c.execute(
                "insert into allocations values(%s,%s,%s,%s,%s,%s)",
                (*key, system, expense.shares[system], amount),
            )
        if contract_systems:
            c.executemany(
                """insert into expense_contract_allocations(period,kind,reference,system,contract,amount)
                values(%s,%s,%s,%s,%s,%s)""",
                [
                    (*key, contract_systems[contract], contract, amount)
                    for contract, amount in expense.contract_amounts.items()
                ],
            )
        sign = -1 if expense.adjustment == "credit" else 1
        net *= sign
        amounts = {system: value * sign for system, value in amounts.items()}
        if remainder:
            remainder *= sign
        event(
            c, user, "cost_recorded", {"period": expense.period, "kind": expense.kind,
              "posted_on":expense.posted_on.isoformat() if expense.posted_on else None,
              "adjustment":expense.adjustment}
        )
        return {
            "net": net,
            "amounts": amounts,
            "remaining": remainder,
            "exact_net": str(net),
            "exact_remaining": str(remainder),
        }


def breakdown(c, period, kind, domain, user=None):
    domains = allowed_domains(c, user)
    rows = c.execute(
        """
    with lines as (
     select system,source,amount,false included,
       jsonb_build_object('amount',amount::text,'source',source,'share',100,'baseline',true) as detail
     from costs where period=%s and kind=%s
     union all
     select system,reference,
       case when e.adjustment='credit' then -a.amount else a.amount end,e.included,
       jsonb_build_object('amount',(case when e.adjustment='credit' then -a.amount else a.amount end)::text,'source',reference,'share',a.share,
       'contract',e.contract,'vendor',e.vendor,'currency',e.currency,'rate',e.rate::text,
       'rated',e.rated,'rate_source',e.rate_source,'vat_percent',e.vat_percent,'category',e.category,
       'adjustment',e.adjustment,'correction_of',e.correction_of,
       'posted_on',e.posted_on,'frequency',e.frequency,'attribution',e.attribution,'account',e.account)
     from allocations a join expenses e using(period,kind,reference) where period=%s and kind=%s
    )
    select s.id,s.data->>'name' as name,s.data->>'domain' as domain,s.data->>'department' as department,s.data->>'lifecycle'='archived' as archived,nullif(trim(s.data->>'owner_group'),'') as owner,
           sum(l.amount) filter(where not l.included) as amount,
           coalesce(bool_or((l.detail->>'baseline')::boolean),false) has_baseline,
           jsonb_agg(l.detail order by l.source) filter(where not l.included) as lines,
           jsonb_agg(l.detail order by l.source) filter(where l.included) as included
    from systems s left join lines l on l.system=s.id
    where (%s='' or s.data->>'domain'=%s) and (%s::text[] is null or s.data->>'domain'=any(%s))
    group by s.id order by amount desc nulls last,s.id""",
        (period, kind, period, kind, domain, domain, domains, domains),
    ).fetchall()
    for row in rows:
        if domains is not None:
            # The share and rate would allow a reader to reconstruct the
            # original, out-of-scope invoice. Never return its identifiers.
            for line in (row["lines"] or []) + (row["included"] or []):
                base = bool(line.get("baseline"))
                if base or line["share"] < 100:
                    amount = line["amount"]
                    line.clear()
                    line.update(
                        redacted=True,
                        source="Годовая база" if base else "Распределённая статья",
                        amount=amount,
                        share=None,
                        baseline=base,
                    )
        row["exact_amount"] = str(row["amount"]) if row["amount"] is not None else None
    ledger = (
        []
        if domain or domains is not None
        else c.execute(
            """select e.*,(case when e.adjustment='credit' then -e.rub_net else e.rub_net end)::text exact_rub_net,
            (case when e.adjustment='credit' then -e.amount else e.amount end)::text exact_amount,
            e.rate::text exact_rate, (case when e.adjustment='credit' then -1 else 1 end) *
                (rub_net-coalesce(sum(a.amount),0)) as remaining from expenses e
        left join allocations a using(period,kind,reference)
        where e.period=%s and e.kind=%s group by e.period,e.kind,e.reference order by reference""",
            (period, kind),
        ).fetchall()
    )
    for row in ledger:
        row["exact_remaining"] = str(row["remaining"])
        row["amount"] = Decimal(row["exact_amount"])
        row["rub_net"] = Decimal(row["exact_rub_net"])
    remainder = sum(x["remaining"] for x in ledger)
    known = [r["amount"] for r in rows if r["amount"] is not None]
    total = sum(known) + remainder if known or (ledger and not domain) else None
    return {
        "rows": rows,
        "restricted": domains is not None,
        "baseline_coverage": sum(r["has_baseline"] for r in rows),
        "total": total,
        "exact_total": str(total) if total is not None else None,
        "exact_remaining": str(remainder),
        "remaining": remainder,
        "expenses": [] if domain else ledger,
        "domains": [
            x["domain"]
            for x in c.execute(
                "select distinct data->>'domain' as domain from systems where (%s::text[] is null or data->>'domain'=any(%s)) order by domain",
                (domains, domains),
            )
        ],
    }
