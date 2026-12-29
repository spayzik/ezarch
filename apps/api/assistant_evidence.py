"""Private, reproducible finance evidence. Never persist the prompt or raw documents."""

import json
from urllib.parse import urlencode
from uuid import UUID

from .core import Jsonb, require, who
from .initiatives import allowed_domains
from .licenses import contracts
from .portfolio import report


def _domains(c, user):
    domains = allowed_domains(c, user)
    return sorted(domains) if domains is not None else None


def _save(c, user, revision, version, systems, evidence):
    row = c.execute(
        """insert into assistant_snapshots
        (actor,role,domains,systems,finance_version,revision,evidence)
        values(%s,%s,%s,%s,%s,%s,%s) returning id,recorded""",
        (
            who(user),
            str(user),
            _domains(c, user),
            sorted(systems),
            version,
            revision,
            Jsonb(json.loads(json.dumps(evidence, default=str))),
        ),
    ).fetchone()
    return "/assistant?snapshot=" + str(row["id"])


def register(api, User, DB):
    @api.get("/assistant/snapshots/{id}")
    def read(id: UUID, user=User, c=DB):
        require(user in ("director", "finance"))
        domains = _domains(c, user)
        row = c.execute(
            """select revision,finance_version,recorded,evidence
           from assistant_snapshots a where id=%s and actor=%s and role=%s
             and domains is not distinct from %s::text[]
             and (%s::text[] is null or not exists(
                select 1 from unnest(a.systems) k(system_id) where not exists(
                  select 1 from systems s where s.id=k.system_id and s.data->>'domain'=any(%s::text[])
                )))""",
            (id, who(user), str(user), domains, domains, domains),
        ).fetchone()
        require(row, "Снимок недоступен", 404)
        evidence = row["evidence"]
        if (
            domains is not None
            and evidence["tool"] == "calculate_tco"
            and evidence.get("scope_format") != 1
        ):
            # Older records flattened shares and invoice metadata into one
            # string. Never try to infer visibility by parsing that string.
            evidence["lines"] = [
                {
                    "system": line["system"],
                    "amount": line["amount"],
                    "reference": "Архивная строка",
                    "basis": "Доступная часть статьи",
                }
                for line in evidence["lines"]
            ]
        return row


def license_facts(c, user, period, q):
    facts = []
    details = []
    refs = set()
    gap = "Нет доступного договора за выбранный год."
    for entry in contracts(c, period, user=user):
        t = entry["terms"]
        if q.casefold() not in (t["contract"].casefold(), t["system"].casefold()):
            continue
        refs.add(t["system"])
        estimate = entry["estimate"]
        remaining = entry["remaining_potential"]
        link = "/costs?" + urlencode({"period": period, "contract": t["contract"]})
        reason = entry.get("reason")
        through_month = (entry.get("reconciliation") or {}).get("through_month")
        day = (entry.get("reconciliation") or {}).get("through_day")
        if not estimate:
            text = f"{t['contract']} · расчёт недоступен · {reason or 'проверьте условия и покрытие'}"
            gap = "Сверьте условия договора и период наблюдения до оценки."
        else:

            def known(value):
                return value if value is not None else "нет данных"

            available = remaining + " ₽" if remaining is not None else "не определён"
            text = (
                f"{t['contract']} · оплачено {t['paid_seats']}, использовано {known(estimate['used'])}, минимум {known(t.get('min_seats'))}, резерв {known(t.get('reserved_seats'))}"
                f" · неактивно {known(estimate.get('inactive'))} · можно сократить {known(estimate.get('seats'))}"
                f" · ставка {t['annual_unit_price_rub']} ₽ за единицу в год · потенциал {available} · подтверждено {estimate['confirmed']} ₽"
            )
            if entry["document"]:
                text += " · документ " + entry["document"]
            else:
                text += " · без подтверждающего документа"
            if reason:
                text += " · " + reason
            if entry.get("needs_review"):
                text += " · нужна повторная сверка суммы"
            gap = "Подтверждённая сумма вычисляется по фактической статье и документу. Проверьте условия продления."
            if day and through_month:
                text += f" · по {day:02d}.{through_month:02d}.{period} включительно"
                gap = "Сверка ограничена указанной датой. Остаток годового потенциала требует отдельных первичных документов."
            elif through_month is not None:
                text += f" · закрытые месяцы 01–{through_month:02d} {period} года"
                gap = "Сверка относится только к закрытым месяцам. Остаток годового потенциала требует отдельных первичных документов."
        facts.append([text, link])
        details.append(
            {
                "system": t["system"],
                "reference": t["contract"],
                "basis": f"Дата наблюдения {t.get('as_of', '—')} · покрытие {t.get('coverage', '—')} · ставка {t.get('annual_unit_price_rub', '—')} ₽ · продление {t.get('renewal') or 'не задано'} · решение до {t.get('review_by') or 'не задано'}",
                "amount": remaining,
                "proof": entry.get("document"),
                "expense": entry.get("reference"),
                "before": entry.get("baseline"),
                "paid": entry.get("paid"),
                "transition": entry.get("transition"),
                **(
                    {
                        "through_month": through_month,
                        **({"through_day": day} if day else {}),
                    }
                    if through_month is not None
                    else {}
                ),
            }
        )
    return facts, gap, refs, details


def renewal_calendar(c, user, days):
    from datetime import timedelta

    today = c.execute("select current_date today").fetchone()["today"]
    end = today + timedelta(days=days)
    domains = allowed_domains(c, user)
    # The license register carries a renewal date, not a contractual expiry.
    rows = c.execute(
        """
    select l.contract,l.system, l.terms->>'renewal' renewal, l.terms->>'review_by' review_by,
           left(l.terms->>'as_of',4) period
    from licenses l join systems s on s.id=l.system
    where (%s::text[] is null or s.data->>'domain'=any(%s))
      and l.terms->>'renewal' between %s and %s
    order by renewal,l.contract limit 21""",
        (domains, domains, today.isoformat(), end.isoformat()),
    ).fetchall()
    facts = []
    details = []
    for row in rows[:20]:
        facts.append(
            [
                f"{row['system']} · договор {row['contract']} · продление {row['renewal']} · уведомить до {row['review_by'] or 'не задано'}",
                "/costs?"
                + urlencode({"period": row["period"], "contract": row["contract"]}),
            ]
        )
        details.append(
            {
                "system": row["system"],
                "reference": row["contract"],
                "basis": "Плановая дата продления " + row["renewal"],
            }
        )
    gap = f"С {today.isoformat()} по {end.isoformat()} включительно. Дата продления лицензии не подтверждает окончание договора."
    if not rows:
        gap = "В этом интервале нет доступных продлений лицензий. " + gap
    if len(rows) > 20:
        gap = "Первые 20 продлений. " + gap
    return facts, gap, {x["system"] for x in details}, details


def savings_report(c, user, period):
    data = report(c, period, "plan", user=user)
    link = "/portfolio?" + urlencode({"period": period, "kind": "plan"})
    confirmed = data["exact_confirmed"]
    potential = data["exact_potential"]
    if confirmed is None and potential is None:
        return (
            [],
            f"За {period} год нет доступных оценок или подтверждённых сумм.",
            set(),
            [],
        )

    def money(amount):
        return "нет данных" if amount is None else str(amount) + " ₽"

    facts = [
        [
            f"За {period} год · подтверждено {money(confirmed)} · потенциал {money(potential)}",
            link,
        ]
    ]
    details = []
    for item in data["renewals"]:
        amount = item["potential"]
        proof = item["document"]
        details.append(
            {
                "system": item["system"],
                "reference": item["contract"],
                "amount": amount,
                "proof": proof,
                "basis": f"Лицензии · подтверждено {money(item['confirmed'])}",
            }
        )
        if len(facts) < 20:
            facts.append(
                [
                    f"{item['system']} · {item['contract']} · потенциал {money(amount)} · подтверждено {money(item['confirmed'])} · "
                    + (proof or "нет документа"),
                    "/costs?"
                    + urlencode({"period": period, "contract": item["contract"]}),
                ]
            )
    for item in data["initiatives"]:
        if item["conflict"]:
            continue
        realized = item["realization"]
        if not realized and not (
            item["status"] == "candidate" and not item["contract"]
        ):
            continue
        amount = realized["net"] if realized else item["amount"]
        label = "Подтверждённый эффект" if realized else "Потенциал"
        details.append(
            {
                "system": item["system"],
                "reference": item["source"],
                "amount": str(amount),
                "proof": realized["document"] if realized else None,
                "basis": label,
            }
        )
        if len(facts) < 20:
            facts.append(
                [f"{item['system']} · {item['source']} · {label} {money(amount)}", link]
            )
    gap = "В расчёте только доступные записи. Потенциал не входит в подтверждённую сумму. Для подтверждения нужны фактические расходы и документ."
    if len(details) > 19:
        gap += " Показаны первые 19 оснований."
    return facts, gap, {d["system"] for d in details}, details


def financial_answer(
    c,
    user,
    tool,
    argument,
    period,
    revision,
    version,
    *,
    kind="plan",
    system=None,
    comparison=None,
    capability=None,
    collection=None,
    period_days=None,
):
    if tool == "license_review" and collection == "dependency":
        found = any(
            argument.casefold()
            in {entry["terms"][key].casefold() for key in ("contract", "system")}
            for entry in contracts(c, period, user=user)
        )
        return (
            [],
            (
                "Условия лицензии не доказывают зависимости от поставщика. Сверьте услуги и возможности замены."
                if found
                else "Нет доступного договора за выбранный год."
            ),
            None,
        )
    if tool == "license_review" and collection == "savings":
        facts, gap, refs, details = savings_report(c, user, period)
    elif tool == "license_review" and collection == "renewals":
        facts, gap, refs, details = renewal_calendar(c, user, period_days)
    elif tool == "license_review":
        facts, gap, refs, details = license_facts(c, user, period, argument)
    else:
        d = report(c, period, kind, user=user)
        link = "/portfolio?" + urlencode({"period": period, "kind": kind})
        rows = [r for r in d["rows"] if system is None or r["id"] == system]
        refs = {r["id"] for r in rows}
        if tool == "compare_capabilities":
            overlaps = [
                x
                for x in d["overlaps"]
                if (system is None or system in x["systems"])
                and (not comparison or set(comparison).issubset(x["systems"]))
                and (
                    not capability
                    or x["capability"].casefold() == capability.casefold()
                )
            ]
            facts = [
                [x["capability"] + " · " + ", ".join(x["systems"]), link]
                for x in overlaps
            ]
            gap = "Взаимозаменяемость не подтверждена. Сверьте общие функции с владельцами."
            details = [
                {
                    "system": s,
                    "reference": x["capability"],
                    "basis": "Зарегистрированная функция",
                }
                for x in overlaps
                for s in x["systems"]
            ]
            refs = {d["system"] for d in details}
        else:
            total = (
                d["total"] if system is None else rows[0]["amount"] if rows else None
            )
            name = "План" if kind == "plan" else "Факт"
            label = f"{name} {period} без НДС" + (f" · {system}" if system else "")
            facts = [[f"{label} · {total} ₽", link]] if total is not None else []
            covered = sum(r["amount"] is not None for r in rows)
            gap = f"{name} доступен для {covered} из {len(rows)} систем. Сверьте исходные статьи в портфеле."
            if not rows or covered < len(rows):
                gap = "Неполное покрытие. " + gap
            details = []
            for r in rows:
                for line in r["lines"] or []:
                    details.append(
                        {
                            "system": r["id"],
                            "reference": line["source"],
                            "amount": line["amount"],
                            "basis": "Базовая сумма"
                            if line.get("baseline")
                            else "Доступная часть статьи"
                            if line.get("redacted")
                            else f"Доля {line['share']}% · {line.get('vendor', '—')} · договор {line.get('contract') or '—'} · курс {line.get('rate', '—')} · {line.get('rate_source') or '—'}",
                        }
                    )
            if system is None:
                details.extend(
                    {
                        "system": "Общие",
                        "reference": row["reference"],
                        "amount": row["remaining"],
                        "basis": "Остаток без распределения",
                    }
                    for row in d["expenses"]
                    if row["remaining"] and not row["included"]
                )
    if not facts:
        return facts, gap, None
    snapshot = _save(
        c,
        user,
        revision,
        version,
        refs,
        {
            "tool": tool,
            "period": period,
            "facts": facts,
            "gap": gap,
            "lines": details,
            "scope_format": 1,
        },
    )
    return facts, gap, snapshot
