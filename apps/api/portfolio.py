import csv
import json
from decimal import Decimal
from pathlib import Path
from typing import Literal

from .core import Jsonb, require
from .expenses import breakdown
from .licenses import contracts, estimate


def seed(c):
    with Path("fixtures/systems.csv").open(encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            c.execute(
                "insert into costs select id,2026,'plan',%s,'systems.csv' from systems where id=%s on conflict do nothing",
                (Decimal(row["plan_rub_2026"]), row["external_id"]),
            )
    terms = json.loads(Path("fixtures/crm.json").read_text())
    c.execute(
        "insert into licenses select id,%s,%s from systems where id=%s on conflict do nothing",
        (terms["contract"], Jsonb(terms), terms["system"]),
    )
    c.execute(
        "insert into functions select id,'Формировать КП' from systems where id in ('CRM','CPQ') on conflict do nothing"
    )


def report(c, period=2026, kind="plan", minimum=None, domain=""):
    data = breakdown(c, period, kind, domain)
    ledger = contracts(c, period, domain)
    # Estimates and documented effects have separate ledgers. A contract with
    # a proof must not also contribute a future opportunity in the same year.
    opportunities = [
        entry
        for entry in ledger
        if entry["estimate"] is not None and entry["net"] is None
    ]
    focus = max(opportunities, key=lambda x: x["estimate"]["potential"], default=None)
    terms = focus["terms"] if focus and kind == "plan" else None
    renewals = []
    for entry in ledger:
        t = entry["terms"]
        value = entry["estimate"]
        renewals.append(
            {
                **{
                    k: t.get(k)
                    for k in (
                        "contract",
                        "system",
                        "review_by",
                        "renewal",
                        "coverage",
                        "can_reduce",
                    )
                },
                "owner": entry["owner"],
                "potential": value["exact_potential"]
                if value and entry["net"] is None
                else None,
                "confirmed": entry["exact"]["confirmed"],
                "document": entry["document"],
                "needs_review": entry["needs_review"],
            }
        )
    potential = (
        sum(x["estimate"]["potential"] for x in opportunities)
        if opportunities
        else None
    )
    if ledger and all(x["net"] is not None and not x["needs_review"] for x in ledger):
        potential = Decimal(0)
    confirmed = (
        sum(x["terms"]["confirmed_savings_rub"] for x in ledger) if ledger else None
    )
    plans = c.execute(
        """with eligible as (
       select * from scenarios where coalesce(plan->'inputs'->>'period','2026')=%s
    )
    select a.*,exists(select 1 from eligible b where b.id<>a.id and
        (a.plan->>'system' in (b.plan->>'system',b.plan->>'replacement')
        or a.plan->>'replacement' in (b.plan->>'system',b.plan->>'replacement'))) as overlap
    from eligible a where %s='' or a.plan->>'system'=any(%s)
    order by a.id desc limit 26""",
        (str(period), domain, [r["id"] for r in data["rows"]]),
    ).fetchall()
    comparison = []
    for year in (period - 1, period):
        for mode in ("plan", "actual"):
            point = (
                data
                if (year, mode) == (period, kind)
                else breakdown(c, year, mode, domain)
            )
            comparison.append(
                {
                    "year": year,
                    "kind": mode,
                    "total": point["total"],
                    "exact_total": point["exact_total"],
                    "covered": sum(x["amount"] is not None for x in point["rows"]),
                }
            )
    vendors = {}
    for line in data["expenses"]:
        vendor = line["vendor"]
        vendors[vendor] = vendors.get(vendor, Decimal(0)) + line["rub_net"]
    return {
        **data,
        "comparison": comparison,
        "vendors": [
            {
                "vendor": k,
                "amount": v,
                "exact_amount": str(v),
                "percent": round(100 * v / data["total"], 2) if data["total"] else None,
            }
            for k, v in sorted(vendors.items())
        ],
        "confirmed": confirmed,
        "exact_confirmed": str(confirmed) if confirmed is not None else None,
        "potential": potential,
        "exact_potential": str(potential) if potential is not None else None,
        "renewals": renewals,
        "assessed": sum(x["estimate"] is not None for x in ledger),
        "terms": terms,
        "estimate": estimate(terms, minimum) if terms else None,
        "overlaps": c.execute(
            """select capability,array_agg(system order by system) systems
               from functions join systems s on s.id=system
               where (%s='' or s.data->>'domain'=%s) and s.data->>'lifecycle' is distinct from 'archived'
               group by capability having count(*)>1 order by capability""",
            (domain, domain),
        ).fetchall(),
        "plans": plans[:25],
        "more_plans": len(plans) > 25,
        "revision": c.execute("select rev from org").fetchone()["rev"],
    }


def register(api, User, DB):
    @api.get("/portfolio")
    @api.get("/costs")
    @api.get("/opportunities")
    def portfolio(
        period: int = 2026,
        domain: str = "",
        kind: Literal["plan", "actual"] = "plan",
        minimum: int | None = None,
        user=User,
        c=DB,
    ):
        require(user in ("director", "finance"))
        return report(c, period, kind, minimum, domain)
