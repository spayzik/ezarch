import csv
import json
from decimal import Decimal
from pathlib import Path
from typing import Literal
from uuid import UUID

from . import initiatives
from .core import Jsonb, require
from .expenses import breakdown
from .finance_dimensions import prior_adjustments, structure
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
    with Path("fixtures/capabilities.csv").open(encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            c.execute(
                "insert into functions select id,%s from systems where id=%s on conflict do nothing",
                (row["capability"], row["system"]),
            )


def report(
    c, period=2026, kind="plan", minimum=None, domain="", user=None, simulation=None
):
    org = c.execute("select rev from org").fetchone()
    require(org, "Сначала создайте организацию", 409)
    data = breakdown(c, period, kind, domain, user=user)
    ledger = contracts(c, period, domain, user=user)
    # Elapsed and future periods are disjoint. Only the remainder contributes
    # to opportunity totals, and an interim proof cannot be resimulated.
    opportunities = [
        entry
        for entry in ledger
        if entry["estimate"] is not None
        and entry["remaining_potential"] is not None
        and (
            entry["net"] is None
            or (entry.get("reconciliation") or {}).get("through_month")
        )
    ]
    selectable = [x for x in opportunities if x["net"] is None and not x.get("blocked")]
    focus = max(selectable, key=lambda x: x["estimate"]["potential"], default=None)
    if simulation:
        focus = next(
            (x for x in selectable if x["terms"]["contract"] == simulation), None
        )
        require(focus, "Нет доступного договора для симуляции", 404)
    terms = focus["terms"] if focus and kind == "plan" else None
    renewals = []
    for entry in ledger:
        t = entry["terms"]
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
                "paid_units": t["paid_seats"],
                "used_units": (entry["estimate"] or {}).get("used"),
                "inactive_units": (entry["estimate"] or {}).get("inactive"),
                "metric": t.get("metric"),
                "as_of": t.get("as_of"),
                "potential": entry["remaining_potential"],
                "confirmed": entry["exact"]["confirmed"],
                "document": entry["document"],
                "needs_review": entry["needs_review"],
                "reason": entry.get("reason"),
            }
        )
    potential = (
        sum(Decimal(x["remaining_potential"]) for x in opportunities)
        if opportunities
        else None
    )
    if (
        potential is None
        and ledger
        and all(x["net"] is not None and not x["needs_review"] for x in ledger)
    ):
        potential = Decimal(0)
    confirmed = (
        sum(x["terms"]["confirmed_savings_rub"] for x in ledger) if ledger else None
    )
    decisions = initiatives.registry(c, period, domain, user)
    realized = [
        Decimal(x["realization"]["net"])
        for x in decisions
        if x["realization"] and not x["conflict"]
    ]
    if realized:
        confirmed = (confirmed or Decimal(0)) + sum(realized)
    documented_contracts = {
        x["terms"]["contract"]: x["terms"]["confirmed_savings_rub"] for x in ledger
    }
    approved = sum(
        max(Decimal(0), x["amount"] - documented_contracts.get(x["contract"], 0))
        for x in decisions
        if x["status"] == "approved" and not x["conflict"]
    )
    additional = [
        x["amount"]
        for x in decisions
        if x["status"] == "candidate" and not x["contract"] and not x["conflict"]
    ]
    if additional:
        potential = (potential or Decimal(0)) + sum(additional)
    visible = [r["id"] for r in data["rows"]]
    # The historical payload can contain third-party systems and opaque
    # dependency text. Its main pair cannot establish the scope of those facts.
    plans = []
    if not data["restricted"]:
        plans = c.execute(
            """with eligible as (
           select * from scenarios where coalesce(plan->'inputs'->>'period','2026')=%s and plan->>'system'=any(%s) and plan->>'replacement'=any(%s)
        )
        select a.*,exists(select 1 from eligible b where b.id<>a.id and
            (a.plan->>'system' in (b.plan->>'system',b.plan->>'replacement')
            or a.plan->>'replacement' in (b.plan->>'system',b.plan->>'replacement'))) as overlap
        from eligible a
        order by a.id desc limit 26""",
            (str(period), visible, visible),
        ).fetchall()
    comparison = []
    for year in (period - 1, period):
        for mode in ("plan", "actual"):
            point = (
                data
                if (year, mode) == (period, kind)
                else breakdown(c, year, mode, domain, user=user)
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
        "structure": structure(c, data),
        "prior_adjustments": prior_adjustments(c, period)
        if kind == "actual" and not domain and not data["restricted"]
        else [],
        "vendors": [
            {
                "vendor": k,
                "amount": v,
                "exact_amount": str(v),
                "percent": round(100 * v / data["total"], 2) if data["total"] else None,
            }
            for k, v in sorted(vendors.items())
        ],
        "initiatives": decisions,
        "approved": approved,
        "exact_approved": str(approved),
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
               where s.id=any(%s) and s.data->>'lifecycle' is distinct from 'archived'
               group by capability having count(*)>1 order by capability""",
            (visible,),
        ).fetchall(),
        "plans": plans[:25],
        "more_plans": len(plans) > 25,
        "revision": org["rev"],
    }


def register(api, User, DB):
    initiatives.register(api, User, DB)

    @api.get("/portfolio")
    @api.get("/costs")
    @api.get("/opportunities")
    def portfolio(
        period: int = 2026,
        domain: str = "",
        kind: Literal["plan", "actual"] = "plan",
        minimum: int | None = None,
        simulation: str = "",
        user=User,
        c=DB,
    ):
        initiatives.finance_read(c, user)
        return report(
            c, period, kind, minimum, domain, user=user, simulation=simulation
        )

    @api.get("/portfolio/export")
    def export(
        period: int = 2026,
        domain: str = "",
        kind: Literal["plan", "actual"] = "plan",
        format: Literal["csv", "xlsx"] = "csv",
        user=User,
        c=DB,
    ):
        import io

        from fastapi import Response

        initiatives.finance_read(c, user)
        view = report(c, period, kind, domain=domain, user=user)
        out = io.StringIO()
        headers = [
            "type",
            "period",
            "kind",
            "system",
            "source",
            "owner",
            "contract",
            "reference",
            "vendor",
            "amount",
            "share",
            "included",
            "currency",
            "rate",
            "rated",
            "rate_source",
            "vat_percent",
            "potential",
            "approved",
            "confirmed",
            "status",
            "evidence",
            "reason",
            "department",
            "account",
            "category",
            "frequency",
            "attribution",
            "posted_on",
            "correction_of",
            "adjustment",
        ]
        if format == "xlsx":
            from openpyxl import Workbook
            from openpyxl.cell import WriteOnlyCell

            book = Workbook(write_only=True)
            sheet = book.create_sheet("EzCost")
            sheet.append(headers)
        else:
            writer = csv.DictWriter(out, fieldnames=headers)
            writer.writeheader()

        def add(record_type, **row):
            cells = {"type": record_type, "period": period, **row}
            if format == "xlsx":
                values = []
                for key in headers:
                    value = cells.get(key)
                    if isinstance(value, (str, Decimal)):
                        # Preserve every decimal digit and write untrusted strings as text.
                        cell = WriteOnlyCell(sheet, value=str(value))
                        cell.data_type = "s"
                        values.append(cell)
                    else:
                        values.append(value)
                sheet.append(values)
                return
            writer.writerow(
                {
                    k: (
                        "'" + v
                        if isinstance(v, str)
                        and v.lstrip().startswith(("=", "+", "-", "@"))
                        else v
                    )
                    for k, v in cells.items()
                }
            )

        for row in view["rows"]:
            for included, lines in [(False, row["lines"]), (True, row["included"])]:
                for line in lines or []:
                    add(
                        "detail" if included else "cost",
                        kind=kind,
                        system=row["id"],
                        department=row.get("department"),
                        owner=row["owner"],
                        included=included,
                        **{
                            k: Decimal(v) if k == "amount" else v
                            for k, v in line.items()
                            if k in headers
                        },
                    )
            if row["exact_amount"] is None:
                add("missing", kind=kind, system=row["id"], owner=row["owner"])
        for item in view["expenses"]:
            if item["remaining"]:
                add(
                    "unallocated",
                    kind=kind,
                    source=item["reference"],
                    vendor=item["vendor"],
                    amount=Decimal(item["exact_remaining"]),
                    account=item["account"],
                    category=item["category"],
                    frequency=item["frequency"],
                    attribution=item["attribution"],
                )
        for row in view["renewals"]:
            add(
                "contract",
                contract=row["contract"],
                system=row["system"],
                owner=row["owner"],
                potential=row["potential"],
                confirmed=row["confirmed"],
                evidence=row["document"],
                reason=row["reason"],
                status="unknown"
                if row["can_reduce"] is None
                else "allowed"
                if row["can_reduce"]
                else "prohibited",
            )
        for item in view["initiatives"]:
            add(
                "initiative",
                system=item["system"],
                owner=item["owner"],
                source=item["source"],
                reference=item["reference"],
                contract=item["contract"],
                kind=item["kind"],
                evidence=item["realization"]["document"]
                if item["realization"]
                else item["evidence"],
                confirmed=item["realization"]["net"]
                if item["realization"] and not item["conflict"]
                else None,
                status=item["status"],
                reason="conflict" if item["conflict"] else "",
                potential=item["exact_amount"]
                if not item["contract"]
                and item["status"] == "candidate"
                and not item["conflict"]
                else None,
                approved=max(
                    Decimal(0),
                    item["amount"]
                    - next(
                        (
                            Decimal(r["confirmed"])
                            for r in view["renewals"]
                            if r["contract"] == item["contract"]
                        ),
                        Decimal(0),
                    ),
                )
                if item["status"] == "approved" and not item["conflict"]
                else None,
            )
        attachment = {
            "Content-Disposition": f'attachment; filename="ezcost-{period}-{kind}.{format}"'
        }
        if format == "xlsx":
            binary = io.BytesIO()
            book.save(binary)
            return Response(
                binary.getvalue(),
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers=attachment,
            )
        return Response(
            out.getvalue().encode("utf-8-sig"),
            media_type="text/csv",
            headers=attachment,
        )

    @api.post("/portfolio/download")
    def prepare_download(
        period: int = 2026,
        domain: str = "",
        kind: Literal["plan", "actual"] = "plan",
        format: Literal["csv", "xlsx"] = "csv",
        user=User,
        c=DB,
    ):
        # Explicit preparation, never a side effect of a public or cached GET.
        require(hasattr(user, "sid"))
        file = export(period, domain, kind, format, user, c)
        require(
            len(file.body) <= 16 * 1024 * 1024,
            "Сузьте выборку для временного хранения файла",
            413,
        )
        require(
            c.execute(
                "select 1 from web_sessions where sid=%s and expires>now() for share",
                (user.sid,),
            ).fetchone(),
            "Сеанс завершён",
            401,
        )
        return c.execute(
            """insert into pending_downloads (sid,principal,role,version,mime,filename,content)
               values (%s,%s,%s,(select version from finance_clock),%s,%s,%s)
               on conflict(sid) do update set id=excluded.id, version=excluded.version,
               valid_until=excluded.valid_until, mime=excluded.mime, filename=excluded.filename,
               content=excluded.content returning id,valid_until""",
            (
                user.sid,
                user.actor,
                str(user),
                file.media_type,
                f"ezcost-{period}-{kind}.{format}",
                bytes(file.body),
            ),
        ).fetchone()

    @api.get("/downloads/{id}")
    def download(id: UUID, user=User, c=DB):
        from fastapi import Response

        require(hasattr(user, "sid"))
        version = initiatives.finance_read(c, user)
        file = c.execute(
            """select mime,filename,content from pending_downloads
               where id=%s and sid=%s and principal=%s and role=%s and version=%s
               and valid_until>clock_timestamp()""",
            (id, user.sid, user.actor, str(user), version),
        ).fetchone()
        require(
            file, "Срок ссылки истёк или права изменены. Создайте выгрузку заново.", 404
        )
        return Response(
            bytes(file["content"]),
            media_type=file["mime"],
            headers={
                "Content-Disposition": 'attachment; filename="'
                + file["filename"]
                + '"',
                "X-Content-Type-Options": "nosniff",
            },
        )
