"""Reconcile immutable license invoices against a documented annual or elapsed period."""

from calendar import monthrange
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from pydantic import Field

from .core import Jsonb, event, require, who
from .discovery import digest
from .initiatives import Label, StrictInput, global_finance, registry

ZERO = Decimal("0.00")


class Part(StrictInput):
    reference: Label
    document: Label


class Reconciliation(StrictInput):
    contract: Label
    period: int = Field(ge=2000, le=2100)
    document: Label
    transition: Annotated[Decimal, Field(ge=0, max_digits=22, decimal_places=2)]
    complete: bool
    through_month: int | None = Field(default=None, ge=1, le=12)
    through_day: int | None = Field(default=None, ge=1, le=31)
    parts: list[Part] = Field(min_length=1, max_length=250)
    expected: str = Field(default="", max_length=64)
    replaces: int | None = Field(default=None, gt=0)
    replacement_reason: Label | None = None


class Cancellation(StrictInput):
    reason: Label


def invoices(c, system, contract, period):
    rows = c.execute(
        """select e.reference,e.contract,e.vendor,e.currency,e.rate::text,e.rated::text,
        e.rate_source,e.vat_percent::text,e.account,a.share::text,
        (case when e.adjustment='credit' then -1 else 1 end*coalesce(part.amount,a.amount))::text amount,
        e.billing_start::text,e.billing_end::text,e.primary_document,
        e.correction_of,e.adjustment,e.posted_on::text,part.contract is not null allocated
        from expenses e join allocations a using(period,kind,reference)
        left join expense_contract_allocations part
          on (part.period,part.kind,part.reference,part.system)=(a.period,a.kind,a.reference,a.system)
          and part.contract=%s
        where e.period=%s and e.kind='actual' and e.category='license'
          and a.system=%s and (e.contract=%s or part.contract is not null or (
              e.contract is null and not exists (
                  select 1 from expense_contract_allocations x
                  where (x.period,x.kind,x.reference)=(e.period,e.kind,e.reference)
              )
          ))
        order by e.reference""",
        (contract, period, system, contract),
    ).fetchall()
    # R11 snapshots remain valid when the underlying invoice has no R12 metadata.
    keys = (
        "billing_start",
        "billing_end",
        "primary_document",
        "correction_of",
        "posted_on",
        "adjustment",
        "allocated",
    )
    for row in rows:
        for key in keys:
            if not row[key]:
                row.pop(key)
    return rows


def shared_documents(evidence):
    return {
        item["document"].lower(): item["invoice"]["reference"]
        for item in evidence["parts"]
        if item["invoice"].get("allocated") and item["invoice"].get("primary_document")
    }


def document_conflict(c, period, docs, exclude=0, shared=None):
    if c.execute(
        """select 1 from saving_proofs where period=%s and lower(document)=any(%s)
        union all select 1 from initiatives where period=%s and lower(realization->>'document')=any(%s)
        limit 1""",
        (period, docs, period, docs),
    ).fetchone():
        return True
    rows = c.execute(
        """select evidence,d.value matched
        from invoice_reconciliations r
        cross join lateral jsonb_array_elements_text(r.evidence->'documents') d(value)
        where r.period=%s and r.cancellation is null and r.id<>%s and d.value=any(%s)""",
        (period, exclude, docs),
    ).fetchall()
    for row in rows:
        reference = (shared or {}).get(row["matched"])
        other = row["evidence"]
        # The same immutable invoice may back distinct, exact allocations.
        # A document attesting a reconciliation cannot be reused.
        if (
            not reference
            or other["document"].lower() == row["matched"]
            or shared_documents(other).get(row["matched"]) != reference
        ):
            return True
    return False


def prorate(value, month):
    return (value * Decimal(month) / 12).quantize(ZERO, rounding=ROUND_HALF_UP)


def elapsed_amount(terms, units, month, day=None):
    """Prorate only the last month by calendar days. Round once per amount."""
    prices = terms.get("monthly_unit_prices")
    year = int(str(terms["as_of"])[:4])
    days = monthrange(year, month)[1]
    require(day is None or 1 <= day <= days, "Такого дня в месяце нет", 422)
    if prices:
        full = sum((Decimal(v) for v in prices[: month - 1]), ZERO)
        partial = Decimal(prices[month - 1]) * (day or days) / days
        value = (full + partial) * units
    else:
        annual = Decimal(str(terms["annual_unit_price_rub"])) * units
        value = annual * ((month - 1) * days + (day or days)) / (12 * days)
    return value.quantize(ZERO, rounding=ROUND_HALF_UP)


def billing_scope(rows, period, through_month, complete, through_day=None):
    if not through_month and not complete:
        return rows
    if not through_month and not any(row.get("billing_start") for row in rows):
        # Only the historical annual flow allows entirely undated invoices.
        return rows
    last_month = through_month or 12
    cutoff = date(period, last_month, through_day or monthrange(period, last_month)[1])
    eligible, intervals = [], []
    for row in rows:
        require(
            row.get("billing_start") and row.get("billing_end"),
            "У счета отсутствует подтверждённый период",
            422,
        )
        start = date.fromisoformat(row["billing_start"])
        end = date.fromisoformat(row["billing_end"])
        if start > cutoff:
            continue
        require(end <= cutoff, "Счёт пересекает границу сверки. Уточните период", 422)
        eligible.append(row)
        if not row.get("correction_of"):
            intervals.append((start, end))
    covered = date(period, 1, 1) - timedelta(days=1)
    for start, end in sorted(intervals):
        if start > covered + timedelta(days=1):
            break
        covered = max(covered, end)
    require(
        covered == cutoff, "Покрытие счетами должно быть непрерывным с начала года", 422
    )
    return eligible


def annual_effect(c, period, contract, terms, evidence, reconciliation=0):
    from .licenses import estimate

    limits = estimate(terms)
    related = [
        i
        for i in registry(c, period)
        if i["contract"] == contract and i["status"] != "rejected"
    ]
    paid = Decimal(evidence["paid"])
    transition = Decimal(evidence["transition"])
    baseline = Decimal(evidence["baseline"])
    net = baseline - paid - transition
    cap = (
        elapsed_amount(
            terms,
            limits["seats"],
            evidence.get("through_month", 12),
            evidence.get("through_day"),
        )
        if limits
        else ZERO
    )
    if (
        evidence["remaining"]
        or not (evidence["complete"] or evidence.get("through_month"))
        or not limits
        or paid < 0
        or not 0 < net
        or baseline - paid > cap
        or any(
            i["conflict"] or i["status"] != "approved" or net > i["amount"]
            for i in related
        )
        or document_conflict(
            c, period, evidence["documents"], reconciliation, shared_documents(evidence)
        )
    ):
        return ZERO
    return net


def preview(c, data):
    from .licenses import stored_terms

    license_row = c.execute(
        "select system,terms from licenses where contract=%s and left(terms->>'as_of',4)=%s",
        (data.contract, str(data.period)),
    ).fetchone()
    require(license_row, "Договор недоступен", 404)
    terms = stored_terms(license_row["terms"])
    current = invoices(c, license_row["system"], data.contract, data.period)
    require(
        not (data.through_month and data.complete),
        "Выберите годовую сверку или закрытый промежуточный период",
        422,
    )
    require(not data.through_day or data.through_month, "Укажите месяц сверки", 422)
    if data.through_month:
        last_day = monthrange(data.period, data.through_month)[1]
        require(
            not data.through_day or data.through_day <= last_day,
            "Такого дня в месяце нет",
            422,
        )
        require(
            data.through_month != 12
            or (data.through_day and data.through_day < last_day),
            "Для полного декабря выберите годовую сверку",
            422,
        )
        closed = date(
            data.period,
            data.through_month,
            data.through_day or last_day,
        )
        require(
            closed < c.execute("select current_date today").fetchone()["today"],
            "Промежуточный период ещё не закрыт",
            422,
        )
    eligible = billing_scope(
        current, data.period, data.through_month, data.complete, data.through_day
    )
    references = {p.reference: p.document for p in data.parts}
    documents = sorted(
        {data.document.lower(), *(p.document.lower() for p in data.parts)}
    )
    require(
        len(references) == len(data.parts) and len(documents) == len(data.parts) + 1,
        "Статьи и первичные документы должны различаться",
        422,
    )
    selected = [row for row in eligible if row["reference"] in references]
    require(
        len(selected) == len(references)
        and all(
            (
                row.get("allocated")
                or (row["contract"] == data.contract and Decimal(row["share"]) == 100)
            )
            and (
                not row.get("primary_document")
                or row["primary_document"].lower()
                == references[row["reference"]].lower()
            )
            for row in selected
        ),
        "Проверьте точную долю договора, первичный документ и период каждого счёта",
        422,
    )
    require(
        len(
            {
                (r["vendor"].casefold(), r["currency"], r["vat_percent"], r["account"])
                for r in selected
            }
        )
        == 1,
        "Проверьте поставщика, валюту, налог и статью учёта",
        422,
    )
    require(
        all(
            not row.get("correction_of") or row["correction_of"] in references
            for row in selected
        ),
        "Корректировка учитывается вместе с исходным счётом",
        422,
    )
    baseline = elapsed_amount(
        terms, terms["paid_seats"], data.through_month or 12, data.through_day
    )
    paid = sum((Decimal(r["amount"]) for r in selected), ZERO)
    evidence = {
        "document": data.document,
        "documents": documents,
        "parts": [
            {"invoice": row, "document": references[row["reference"]]}
            for row in selected
        ],
        "invoice_digest": digest(eligible),
        "terms_digest": digest(license_row["terms"]),
        "remaining": [
            r["reference"] for r in eligible if r["reference"] not in references
        ],
        "baseline": str(baseline),
        "paid": str(paid),
        "transition": str(data.transition.quantize(ZERO)),
        "complete": data.complete,
    }
    if data.through_month:
        evidence["through_month"] = data.through_month
        if data.through_day:
            evidence["through_day"] = data.through_day
    return evidence, terms


def augment(c, row, active, period):
    from fastapi import HTTPException

    entry = active.get(row["terms"]["contract"])
    if not entry or row["net"] is not None:
        return
    evidence = entry["evidence"]
    month = evidence.get("through_month")
    row["reconciliation"] = {"id": entry["id"], "complete": evidence["complete"]}
    if month:
        row["reconciliation"]["through_month"] = month
        if "through_day" in evidence:
            row["reconciliation"]["through_day"] = evidence["through_day"]
    elif not evidence["complete"]:
        return
    terms = row["terms"]
    contract = terms["contract"]
    system = terms["system"]
    try:
        current = billing_scope(
            invoices(c, system, contract, period),
            period,
            month,
            evidence["complete"],
            evidence.get("through_day"),
        )
        scope_matches = digest(current) == evidence["invoice_digest"]
    except HTTPException:
        scope_matches = False
    row.update(
        net=Decimal(evidence["baseline"])
        - Decimal(evidence["paid"])
        - Decimal(evidence["transition"]),
        baseline=Decimal(evidence["baseline"]),
        paid=Decimal(evidence["paid"]),
        transition=Decimal(evidence["transition"]),
        document=evidence["document"],
        reference=None,
        incomplete=(
            digest(terms) != evidence["terms_digest"]
            or not scope_matches
            or not annual_effect(c, period, contract, terms, evidence, entry["id"])
        ),
    )


def register(api, User, DB):
    def reconcile(data, user, c, commit):
        global_finance(c, user, write=commit)
        if commit:
            # Match the locking discipline of invoice imports and legacy proofs.
            c.execute("lock table costs in share row exclusive mode")
        evidence, raw_terms = preview(c, data)
        fingerprint = digest(evidence)
        active = c.execute(
            """select id,fingerprint from invoice_reconciliations
            where contract=%s and period=%s and cancellation is null""",
            (data.contract, data.period),
        ).fetchone()
        exact = active and active["fingerprint"] == fingerprint
        require(
            bool(data.replaces) == bool(data.replacement_reason),
            "При замене укажите номер и основание сверки",
            422,
        )
        if data.replaces and not exact:
            require(
                active and data.replaces == active["id"],
                "Сверка уже изменилась. Откройте актуальную версию",
                409,
            )
        exclude = active["id"] if active and (exact or data.replaces) else 0
        confirmed = annual_effect(
            c, data.period, data.contract, raw_terms, evidence, exclude
        )
        require(
            not (data.complete or data.through_month) or confirmed > 0,
            "Для подтверждения сверьте закрытый период, счета, условия и инициативы",
            422,
        )
        result = {**evidence, "fingerprint": fingerprint, "confirmed": str(confirmed)}
        if not commit:
            return result
        require(
            data.expected == fingerprint, "Данные изменились. Повторите сверку", 409
        )
        if exact:
            return {**result, "id": exclude}
        require(not active or data.replaces, "Сначала отмените текущую сверку", 409)
        require(
            not c.execute(
                "select 1 from saving_proofs where contract=%s and period=%s",
                (data.contract, data.period),
            ).fetchone(),
            "Договор уже подтверждён",
            409,
        )
        require(
            not document_conflict(
                c,
                data.period,
                evidence["documents"],
                exclude,
                shared_documents(evidence),
            ),
            "Первичный документ уже учтён",
            409,
        )
        if data.replaces:
            retire(c, user, data.replaces, data.replacement_reason)
        saved = c.execute(
            """insert into invoice_reconciliations(contract,period,fingerprint,evidence,actor)
            values(%s,%s,%s,%s,%s) returning id""",
            (data.contract, data.period, fingerprint, Jsonb(evidence), who(user)),
        ).fetchone()
        if data.replaces:
            c.execute(
                "update invoice_reconciliations set cancellation=cancellation||jsonb_build_object('replaced_by',%s::bigint) where id=%s",
                (saved["id"], data.replaces),
            )
        event(c, user, "invoice_reconciled", saved)
        return {**result, **saved}

    def retire(c, user, id, reason):
        saved = c.execute(
            """update invoice_reconciliations set cancellation=jsonb_build_object(
            'reason',%s::text,'actor',%s::text,'time',clock_timestamp()) where id=%s
            and cancellation is null returning id""",
            (reason, who(user), id),
        ).fetchone()
        require(saved, "Активная сверка не найдена", 404)
        event(c, user, "invoice_reconciliation_cancelled", saved)
        return saved

    @api.post("/savings/reconciliations/preview")
    def inspect(data: Reconciliation, user=User, c=DB):
        return reconcile(data, user, c, False)

    @api.post("/savings/reconciliations")
    def save(data: Reconciliation, user=User, c=DB):
        return reconcile(data, user, c, True)

    @api.get("/savings/reconciliations/{id}")
    def details(id: int, user=User, c=DB):
        global_finance(c, user, write=False)
        row = c.execute(
            "select * from invoice_reconciliations where id=%s", (id,)
        ).fetchone()
        require(row, "Сверка недоступна", 404)
        return row

    @api.post("/savings/reconciliations/{id}/cancel")
    def cancel(id: int, data: Cancellation, user=User, c=DB):
        global_finance(c, user)
        c.execute("lock table costs in share row exclusive mode")
        return retire(c, user, id, data.reason)
