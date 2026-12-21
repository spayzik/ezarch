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
             vendor,account,vat_percent,rub_net,rate_source,contract,included)
             values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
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
            ),
        ).fetchone()
        require(saved, "Строка уже зарегистрирована", 409)
        for system, amount in amounts.items():
            c.execute(
                "insert into allocations values(%s,%s,%s,%s,%s,%s)",
                (*key, system, expense.shares[system], amount),
            )
        event(
            c, user, "cost_recorded", {"period": expense.period, "kind": expense.kind}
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
     select system,reference,a.amount,e.included,
       jsonb_build_object('amount',a.amount::text,'source',reference,'share',a.share,
       'contract',e.contract,'vendor',e.vendor,'currency',e.currency,'rate',e.rate::text,
       'rated',e.rated,'rate_source',e.rate_source,'vat_percent',e.vat_percent,'category',e.category)
     from allocations a join expenses e using(period,kind,reference) where period=%s and kind=%s
    )
    select s.id,s.data->>'name' as name,s.data->>'domain' as domain,nullif(trim(s.data->>'owner_group'),'') as owner,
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
            """select e.*,e.rub_net::text exact_rub_net,e.amount::text exact_amount,e.rate::text exact_rate,rub_net-coalesce(sum(a.amount),0) as remaining from expenses e
        left join allocations a using(period,kind,reference)
        where e.period=%s and e.kind=%s group by e.period,e.kind,e.reference order by reference""",
            (period, kind),
        ).fetchall()
    )
    for row in ledger:
        row["exact_remaining"] = str(row["remaining"])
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
