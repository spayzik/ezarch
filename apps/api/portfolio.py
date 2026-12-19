import csv
import json
from decimal import Decimal
from pathlib import Path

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
    terms = next(
        (
            x["terms"]
            for x in ledger
            if x["terms"]["contract"] == "CRM-24" and kind == "plan"
        ),
        None,
    )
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
                "percent": round(100 * v / data["total"], 2) if data["total"] else None,
            }
            for k, v in sorted(vendors.items())
        ],
        "confirmed": sum(x["terms"]["confirmed_savings_rub"] for x in ledger)
        if ledger
        else None,
        "terms": terms,
        "estimate": estimate(terms, minimum) if terms else None,
        "overlaps": c.execute(
            "select capability,array_agg(system order by system) systems from functions group by capability having count(*)>1"
        ).fetchall(),
        "plans": c.execute(
            "select * from scenarios where coalesce(plan->'inputs'->>'period','2026')=%s order by id desc limit 25",
            (str(period),),
        ).fetchall(),
        "revision": c.execute("select rev from org").fetchone()["rev"],
    }


def register(api, User, DB):
    @api.get("/portfolio")
    @api.get("/costs")
    @api.get("/opportunities")
    def portfolio(
        period: int = 2026,
        domain: str = "",
        kind: str = "plan",
        minimum: int | None = None,
        user=User,
        c=DB,
    ):
        require(user in ("director", "finance"))
        return report(c, period, kind, minimum, domain)
