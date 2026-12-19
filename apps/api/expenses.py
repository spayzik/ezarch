from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .core import event, require


class Expense(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reference: str = Field(min_length=1, max_length=96)
    period: int = Field(ge=2000, le=2100)
    kind: Literal["plan", "actual"]
    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    currency: str = Field(pattern="^[A-Z]{3}$")
    rate: Decimal = Field(gt=0, max_digits=16, decimal_places=6)
    rated: date | None = None
    category: Literal["license", "support", "service", "infra"]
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


def register(api, User, DB):
    @api.post("/costs")
    def add(expense: Expense, user=User, c=DB):
        require(user == "finance")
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
        require(
            not c.execute(
                "select 1 from licenses where contract=%s and terms->>'included_in_plan'='true' and %s=2026 and %s='plan'",
                (expense.reference, expense.period, expense.kind),
            ).fetchone(),
            "Договор уже включён в план",
            409,
        )
        saved = c.execute(
            """insert into expenses values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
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
        return {"net": net, "amounts": amounts, "remaining": remainder}


def breakdown(c, period, kind, domain):
    rows = c.execute(
        """
    with lines as (
     select system,source,amount,100 as share from costs where period=%s and kind=%s
     union all select system,reference,amount,share from allocations where period=%s and kind=%s
    )
    select s.id,s.data->>'name' as name,s.data->>'domain' as domain,sum(l.amount) as amount,
           jsonb_agg(jsonb_build_object('amount',l.amount::text,'source',l.source,'share',l.share)
           order by l.source) filter(where l.system is not null) as lines
    from systems s left join lines l on l.system=s.id
    where (%s='' or s.data->>'domain'=%s)
    group by s.id order by amount desc nulls last,s.id""",
        (period, kind, period, kind, domain, domain),
    ).fetchall()
    ledger = c.execute(
        """select e.*,rub_net-coalesce(sum(a.amount),0) as remaining from expenses e
        left join allocations a using(period,kind,reference)
        where e.period=%s and e.kind=%s group by e.period,e.kind,e.reference order by reference""",
        (period, kind),
    ).fetchall()
    remainder = sum(x["remaining"] for x in ledger) if not domain else 0
    known = [r["amount"] for r in rows if r["amount"] is not None]
    total = sum(known) + remainder if known or (ledger and not domain) else None
    return {
        "rows": rows,
        "total": total,
        "remaining": remainder,
        "expenses": [] if domain else ledger,
        "domains": [
            x["domain"]
            for x in c.execute(
                "select distinct data->>'domain' as domain from systems order by domain"
            )
        ],
    }
