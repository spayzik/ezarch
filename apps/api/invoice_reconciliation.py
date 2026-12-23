"""Reconcile a bounded set of whole, explicitly attributed license invoices."""

from decimal import Decimal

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
    transition: Decimal = Field(ge=0, max_digits=22, decimal_places=2)
    complete: bool
    parts: list[Part] = Field(min_length=1, max_length=250)
    expected: str = Field(default="", max_length=64)


class Cancellation(StrictInput):
    reason: Label


def invoices(c, system, contract, period):
    return c.execute(
        """select e.reference,e.contract,e.vendor,e.currency,e.rate::text,e.rated::text,
        e.rate_source,e.vat_percent::text,e.account,a.share::text,a.amount::text
        from expenses e join allocations a using(period,kind,reference)
        where e.period=%s and e.kind='actual' and e.category='license'
        and a.system=%s and (e.contract=%s or e.contract is null) order by e.reference""",
        (period, system, contract),
    ).fetchall()


def document_conflict(c, period, docs, exclude=0):
    return c.execute(
        """select 1 from saving_proofs where period=%s and lower(document)=any(%s)
        union all select 1 from initiatives where period=%s and lower(realization->>'document')=any(%s)
        union all select 1 from invoice_reconciliations r
        cross join lateral jsonb_array_elements_text(r.evidence->'documents') d(value)
        where r.period=%s and r.cancellation is null and r.id<>%s and d.value=any(%s)
        limit 1""",
        (period, docs, period, docs, period, exclude, docs),
    ).fetchone()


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
    if (
        evidence["remaining"]
        or not evidence["complete"]
        or not limits
        or not 0 < net
        or baseline - paid > limits["potential"]
        or any(
            i["conflict"] or i["status"] != "approved" or net > i["amount"]
            for i in related
        )
        or document_conflict(c, period, evidence["documents"], reconciliation)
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
    system = license_row["system"]
    terms = stored_terms(license_row["terms"])
    current = invoices(c, system, data.contract, data.period)
    references = {p.reference: p.document for p in data.parts}
    documents = sorted(
        {data.document.lower(), *(p.document.lower() for p in data.parts)}
    )
    require(
        len(references) == len(data.parts) and len(documents) == len(data.parts) + 1,
        "Статьи и первичные документы должны различаться",
        422,
    )
    selected = [row for row in current if row["reference"] in references]
    require(
        len(selected) == len(references)
        and all(
            row["contract"] == data.contract and Decimal(row["share"]) == 100
            for row in selected
        ),
        "Укажите полные статьи с точным номером договора",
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
    baseline = (Decimal(terms["annual_unit_price_rub"]) * terms["paid_seats"]).quantize(
        ZERO
    )
    paid = sum((Decimal(r["amount"]) for r in selected), ZERO)
    evidence = {
        "document": data.document,
        "documents": documents,
        "parts": [
            {"invoice": row, "document": references[row["reference"]]}
            for row in selected
        ],
        "invoice_digest": digest(current),
        "terms_digest": digest(license_row["terms"]),
        "remaining": [
            r["reference"] for r in current if r["reference"] not in references
        ],
        "baseline": str(baseline),
        "paid": str(paid),
        "transition": str(data.transition.quantize(ZERO)),
        "complete": data.complete,
    }
    return evidence, terms


def augment(c, row, active, period):
    entry = active.get(row["terms"]["contract"])
    if not entry or row["net"] is not None:
        return
    evidence = entry["evidence"]
    row["reconciliation"] = {"id": entry["id"], "complete": evidence["complete"]}
    # Staged invoices have a separate status and contribute zero.
    if not evidence["complete"]:
        return
    terms = row["terms"]
    contract = terms["contract"]
    system = terms["system"]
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
            or digest(invoices(c, system, contract, period))
            != evidence["invoice_digest"]
            or not annual_effect(c, period, contract, terms, evidence, entry["id"])
        ),
    )


def register(api, User, DB):
    def reconcile(data, user, c, commit):
        global_finance(c, user)
        # Match the locking discipline of invoice imports and legacy proofs.
        c.execute("lock table costs in share row exclusive mode")
        evidence, raw_terms = preview(c, data)
        fingerprint = digest(evidence)
        active = c.execute(
            """select id,fingerprint from invoice_reconciliations
            where contract=%s and period=%s and cancellation is null""",
            (data.contract, data.period),
        ).fetchone()
        exclude = active["id"] if active and active["fingerprint"] == fingerprint else 0
        confirmed = annual_effect(
            c, data.period, data.contract, raw_terms, evidence, exclude
        )
        require(
            not data.complete or confirmed > 0,
            "Для подтверждения сверьте годовой комплект, условия и инициативы",
            422,
        )
        result = {**evidence, "fingerprint": fingerprint, "confirmed": str(confirmed)}
        if not commit:
            return result
        require(
            data.expected == fingerprint, "Данные изменились. Повторите сверку", 409
        )
        if exclude:
            return {**result, "id": exclude}
        require(not active, "Сначала отмените текущую сверку", 409)
        require(
            not c.execute(
                "select 1 from saving_proofs where contract=%s and period=%s",
                (data.contract, data.period),
            ).fetchone(),
            "Договор уже подтверждён",
            409,
        )
        require(
            not document_conflict(c, data.period, evidence["documents"]),
            "Первичный документ уже учтён",
            409,
        )
        saved = c.execute(
            """insert into invoice_reconciliations(contract,period,fingerprint,evidence,actor)
            values(%s,%s,%s,%s,%s) returning id""",
            (data.contract, data.period, fingerprint, Jsonb(evidence), who(user)),
        ).fetchone()
        event(c, user, "invoice_reconciled", saved)
        return {**result, **saved}

    @api.post("/savings/reconciliations/preview")
    def inspect(data: Reconciliation, user=User, c=DB):
        return reconcile(data, user, c, False)

    @api.post("/savings/reconciliations")
    def save(data: Reconciliation, user=User, c=DB):
        return reconcile(data, user, c, True)

    @api.get("/savings/reconciliations/{id}")
    def details(id: int, user=User, c=DB):
        global_finance(c, user)
        row = c.execute(
            "select * from invoice_reconciliations where id=%s", (id,)
        ).fetchone()
        require(row, "Сверка недоступна", 404)
        return row

    @api.post("/savings/reconciliations/{id}/cancel")
    def cancel(id: int, data: Cancellation, user=User, c=DB):
        global_finance(c, user)
        c.execute("lock table costs in share row exclusive mode")
        saved = c.execute(
            """update invoice_reconciliations set cancellation=jsonb_build_object(
            'reason',%s::text,'actor',%s::text,'time',clock_timestamp()) where id=%s
            and cancellation is null returning id""",
            (data.reason, who(user), id),
        ).fetchone()
        require(saved, "Активная сверка не найдена", 404)
        event(c, user, "invoice_reconciliation_cancelled", saved)
        return saved
