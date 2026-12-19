from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .core import Jsonb, event, require, who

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
    can_reduce: bool = True
    paid_seats: Units
    min_seats: Units | None = None
    reserved_seats: Units = 0
    annual_unit_price_rub: Money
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


def estimate(t, minimum=None):
    if t["coverage"] != "complete" or t.get("min_seats") is None:
        return None
    metric = t.get("metric", "named")
    key = {
        "named": "active_unique_90d",
        "concurrent": "peak",
        "server": "deployed_units",
    }[metric]
    used = t.get(key)
    if used is None or (metric == "server" and not t.get("metric_unit")):
        return None
    paid = t["paid_seats"]
    floor = t["min_seats"] if minimum is None else minimum
    require(0 <= floor <= paid, "Проверьте минимум", 422)
    unused = max(0, paid - used)
    seats = max(0, min(unused - t["reserved_seats"], paid - floor))
    if not t.get("can_reduce", True):
        seats = 0
    unit = Decimal(t["annual_unit_price_rub"])
    return {
        "used": used,
        "inactive": unused,
        "gross": unused * unit,
        "seats": seats,
        "potential": seats * unit,
        "confirmed": t.get("confirmed_savings_rub", 0),
    }


def contracts(c, period, domain=""):
    rows = c.execute(
        """select l.terms,p.net,p.reference,p.document,p.baseline,p.paid,p.transition
       from licenses l join systems s on s.id=l.system
       left join saving_proofs p on p.contract=l.contract and p.period=%s
       where left(l.terms->>'as_of',4)=%s and (%s='' or s.data->>'domain'=%s)
       order by l.terms->>'review_by',l.contract""",
        (period, str(period), domain, domain),
    ).fetchall()
    for r in rows:
        t = r["terms"]
        t["confirmed_savings_rub"] = max(Decimal(0), r["net"] or 0)
        r["estimate"] = estimate(t)
    return rows


def register(api, User, DB):
    @api.get("/licenses")
    def list_licenses(period: int = 2026, user=User, c=DB):
        require(user in ("finance", "director"))
        return contracts(c, period)

    @api.post("/licenses")
    def register_contract(data: Contract, user=User, c=DB):
        require(user == "finance")
        require(
            data.review_by <= data.renewal and (data.min_seats or 0) <= data.paid_seats,
            "Проверьте срок и минимальный пакет",
            422,
        )
        terms = data.model_dump(mode="json")
        require(
            c.execute("select 1 from systems where id=%s", (data.system,)).fetchone(),
            "Система не найдена",
            404,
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
        require(user == "finance")
        row = c.execute(
            """select l.terms,l.system,a.amount,a.period from licenses l join allocations a
          on a.system=l.system and a.kind='actual' and a.period=left(l.terms->>'as_of',4)::int
          join expenses e using(period,kind,reference)
          where l.contract=%s and a.reference=%s and e.category='license'""",
            (data.contract, data.reference),
        ).fetchone()
        require(
            row, "Нужна фактическая статья лицензии за тот же период и систему", 422
        )
        t = row["terms"]
        baseline = Decimal(t["annual_unit_price_rub"]) * t["paid_seats"]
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
        event(c, user, "savings_documented", {"period": row["period"]})
        return proof
