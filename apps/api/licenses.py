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
    included_in_plan: bool = False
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
    floor = max(floor, t["min_seats"])
    unused = max(0, paid - used)
    seats = max(0, min(unused - t["reserved_seats"], paid - floor))
    if not t.get("can_reduce", True):
        seats = 0
    unit = Decimal(str(t["annual_unit_price_rub"]))
    return {
        "used": used,
        "inactive": unused,
        "gross": unused * unit,
        "seats": seats,
        "potential": seats * unit,
        "exact_potential": str(seats * unit),
        "exact_gross": str(unused * unit),
        "confirmed": t.get("confirmed_savings_rub", 0),
    }


# Both proof creation and later revalidation check the complete invoice set.
# A later actual line can invalidate what looked like the final annual payment.
OTHER_INVOICE = """exists(
  select 1 from expenses extra join allocations part using(period,kind,reference)
  where extra.period=a.period and extra.kind='actual' and extra.category='license'
    and part.system=l.system and extra.reference<>a.reference
    and (extra.contract=l.contract or extra.contract is null)
)"""


def contracts(c, period, domain=""):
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
       where left(l.terms->>'as_of',4)=%s and (%s='' or s.data->>'domain'=%s)
       order by l.terms->>'review_by',l.contract""",
        (period, str(period), domain, domain),
    ).fetchall()
    for r in rows:
        t = r["terms"]
        limit = estimate(t)
        r["needs_review"] = r["net"] is not None and (
            limit is None
            or r["baseline"] - r["paid"] > limit["potential"]
            or r["incomplete"]
        )
        t["confirmed_savings_rub"] = (
            max(Decimal(0), r["net"] or 0) if not r["needs_review"] else Decimal(0)
        )
        r["estimate"] = estimate(t)
        r["exact"] = {
            key: str(r[key]) if r[key] is not None else None
            for key in ("net", "baseline", "paid", "transition")
        }
        r["exact"]["confirmed"] = str(t["confirmed_savings_rub"])
    return rows


def register(api, User, DB):
    @api.get("/licenses")
    def list_licenses(period: int = 2026, domain: str = "", user=User, c=DB):
        require(user in ("finance", "director"))
        return contracts(c, period, domain)

    @api.post("/licenses")
    def register_contract(data: Contract, user=User, c=DB):
        require(user == "finance")
        require(
            2000 <= data.as_of.year <= 2100
            and data.as_of <= data.renewal
            and data.review_by <= data.renewal
            and (data.min_seats or 0) <= data.paid_seats
            and data.reserved_seats <= data.paid_seats,
            "Проверьте срок и минимальный пакет",
            422,
        )
        terms = data.model_dump(mode="json")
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
        require(user == "finance")
        c.execute("lock table costs in share row exclusive mode")
        row = c.execute(
            f"""select l.terms,l.system,a.amount,a.period,a.share,e.contract,{OTHER_INVOICE} as incomplete
          from licenses l join allocations a
          on a.system=l.system and a.kind='actual' and a.period=left(l.terms->>'as_of',4)::int
          join expenses e using(period,kind,reference)
          where l.contract=%s and a.reference=%s and e.category='license'""",
            (data.contract, data.reference),
        ).fetchone()
        require(
            row, "Нужна фактическая статья лицензии за тот же период и систему", 422
        )
        t = row["terms"]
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
        limit = estimate(t)
        require(
            limit is not None and baseline - row["amount"] <= limit["potential"],
            "Проверьте полноту данных, право сокращения, сумму и минимальный пакет",
            422,
        )
        require(
            not c.execute(
                "select 1 from saving_proofs where period=%s and lower(document)=lower(%s)",
                (row["period"], data.document),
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
        event(c, user, "savings_documented", {"period": row["period"]})
        return proof
