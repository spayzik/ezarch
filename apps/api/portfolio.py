import csv
import json
from decimal import Decimal
from pathlib import Path

from .core import Jsonb, event, require, who
from .expenses import breakdown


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


def estimate(t, minimum=None):
    if t["coverage"] != "complete" or t.get("min_seats") is None:
        return None
    paid = t["paid_seats"]
    floor = t["min_seats"] if minimum is None else minimum
    require(0 <= floor <= paid, "Проверьте минимум", 422)
    unused = paid - t["active_unique_90d"]
    seats = max(0, min(unused - t["reserved_seats"], paid - floor))
    return {
        "inactive": unused,
        "seats": seats,
        "potential": seats * Decimal(t["annual_unit_price_rub"]),
        "confirmed": t["confirmed_savings_rub"],
    }


def report(c, period=2026, kind="plan", minimum=None, domain=""):
    data = breakdown(c, period, kind, domain)
    terms = c.execute("select terms from licenses where contract='CRM-24'").fetchone()
    terms = (
        terms["terms"]
        if terms
        and period == 2026
        and kind == "plan"
        and any(r["id"] == "CRM" for r in data["rows"])
        else None
    )
    return {
        **data,
        "terms": terms,
        "estimate": estimate(terms, minimum) if terms else None,
        "overlaps": c.execute(
            "select capability,array_agg(system order by system) systems from functions group by capability having count(*)>1"
        ).fetchall(),
        "plans": c.execute("select * from scenarios order by id desc").fetchall(),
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

    @api.post("/impact/preview")
    def impact(
        revision: int,
        system: str,
        replacement: str,
        save: bool = False,
        user=User,
        c=DB,
    ):
        require(user in ("director", "finance"))
        require(
            c.execute("select rev from org for share").fetchone()["rev"] == revision,
            "База изменилась",
            409,
        )
        require(
            c.execute(
                "select count(*) n from systems where id in (%s,%s)",
                (system, replacement),
            ).fetchone()["n"]
            == 2,
            "Проверьте выбор",
            422,
        )
        plan = {
            "system": system,
            "replacement": replacement,
            "affected": [
                x["data"]
                for x in c.execute(
                    "select data from flows where sender=%s or receiver=%s",
                    (system, system),
                )
            ],
        }
        if save:
            c.execute(
                "insert into scenarios(base,actor,plan) values(%s,%s,%s)",
                (revision, who(user), Jsonb(plan)),
            )
            event(c, user, "scenario", system)
        return plan
