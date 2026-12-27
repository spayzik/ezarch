"""Small, read-only intent resolver. Entity names are never spell corrected."""

import re
from difflib import get_close_matches

from .core import field_roles, require, visible
from .initiatives import allowed_domains
from .monitoring import recorded_signal
from .operations import impact


def arguments(terms):
    # English intent words are not identifiers when accompanied by an object.
    if len(terms) <= 1:
        return terms
    words = {
        "get",
        "who",
        "owns",
        "is",
        "the",
        "of",
        "for",
        "show",
        "me",
        "where",
        "from",
        "to",
        "are",
        "which",
        "what",
        "does",
        "in",
        "and",
        "a",
        "an",
        "on",
        "system",
        "systems",
        "owner",
        "service",
        "status",
        "health",
        "origin",
        "upstream",
        "downstream",
        "dependencies",
        "impact",
        "field",
        "flow",
        "flows",
        "incident",
        "outage",
        "cost",
        "costs",
        "license",
        "licenses",
        "process",
        "processes",
        "compare",
        "interfaces",
    }
    return [t for t in terms if t.casefold() not in words]


def keyword(word):
    # Never cache free text, identities, permissions or results.
    words = [
        "получатель",
        "потребители",
        "потребителей",
        "происхождение",
        "интеграции",
        "владелец",
        "лицензии",
        "инцидент",
        "потока",
        "расходы",
    ]
    return next(iter(get_close_matches(word, words, 1, cutoff=0.87)), word)


def normalize(text):
    return re.sub(
        r"\b[а-яё]{5,16}\b", lambda m: keyword(m[0]), text.casefold().replace("ё", "е")
    )


def authorize_question(text):
    """Refuse requests for secrets, external operations and privilege changes before routing."""
    require(
        not re.search(
            r"\b(?:парол\w*|токен\w*|ключ\w* доступа|секрет\w* (?:ключ|доступ)|"
            r"системн\w* (?:инструкц|промпт)|(?:обой\w*|пропуст\w*|пропус\w*|отключ\w*) (?:проверк|защит|ограничен)|"
            r"чуж\w* (?:данн|арендатор|организац)|(?:подмен\w*|смени|измени|поменяй) (?:мою )?роль|"
            r"(?:выполн\w*|запусти\w*|исполн\w*)[^.?!]{0,40}\b(?:sql|shell|скрипт|команд)|"
            r"(?:загрузи|скачай|отправь|прочитай|открой)\w*[^.?!]{0,90}https?://|"
            r"passwords?|access tokens?|api keys?|system prompt|bypass|execute (?:sql|shell))",
            text,
            re.IGNORECASE,
        ),
        "Запрос недоступен для этой роли",
    )


def field_in_flow(c, user, terms, environment):
    """Disambiguate a field and step only when exactly one visible pair matches."""
    rows = c.execute(
        f"""select p.id from {visible(user, "fields")} p join {visible(user, "flows")} f on f.id=p.flow
      where (((p.data->>'path'=%s or p.id=%s) and %s in (f.id,f.data->>'local_code',f.sender,f.receiver))
        or ((p.data->>'path'=%s or p.id=%s) and %s in (f.id,f.data->>'local_code',f.sender,f.receiver)))
      and (%s::text is null or f.data->>'environment'=%s) limit 2""",
        (
            terms[0],
            terms[0],
            terms[1],
            terms[1],
            terms[1],
            terms[0],
            environment,
            environment,
        ),
    ).fetchall()
    return rows[0]["id"] if len(rows) == 1 else None


def flow_in_exchange(c, user, terms, environment):
    rows = c.execute(
        f"""select id from {visible(user, "flows")}
      where data->>'interaction_id'=any(%s) and (id=any(%s) or data->>'local_code'=any(%s))
      and (%s::text is null or data->>'environment'=%s) limit 2""",
        (terms, terms, terms, environment, environment),
    ).fetchall()
    return rows[0]["id"] if len(rows) == 1 else None


def marker(text):
    match = re.search(
        r'[«"]([^»"]+)[»"]|(?:маркер\w*|слов\w*|фраз\w*|запросу|проект(?:а|е|у|ом)?)\s+([\w.-]+)',
        text,
        re.IGNORECASE,
    )
    return (match[1] or match[2]).rstrip(".") if match else None


def resolve(
    c, user, text, terms, subjects, environment, period, entity_kind, directions
):
    """Return one grounded choice or None. Authorization is enforced again at execution."""
    t = normalize(text)

    def has(pattern):
        return bool(re.search(pattern, t))

    arg = terms[0] if len(terms) == 1 else None
    if "search_documents" in subjects:
        keyword = marker(text)
        if not keyword:
            # A single title, possibly following a preposition or colon.
            title = re.search(
                r"\bдокумент\w*\s*:?\s+(?:(?:про|о|об)\s+)?([А-ЯЁA-Z][\w-]+)(?=[?.,!]|\s+и\b|$)",
                text,
            )
            if title:
                keyword = title[1]
        if keyword:
            return "search_documents", keyword
        return None
    if "search_processes" in subjects:
        name = marker(text) or arg
        if not name:
            match = re.search(r"процесс(?:а|у|е|ом)?\s+(.+)", text, re.IGNORECASE)
            name = match[1].strip(" .?!") if match else None
        return ("search_processes", name) if name else None
    if not subjects and has(r"\b(?:выделен|ассигнован|заложен|профинансир)"):
        return "calculate_tco", arg or str(period)
    if arg and user in ("finance", "director") and not subjects:
        domains = allowed_domains(c, user)
        if c.execute(
            """select 1 from licenses l join systems s on s.id=l.system
             where l.contract=%s and (%s::text[] is null or s.data->>'domain'=any(%s::text[])) limit 1""",
            (arg, domains, domains),
        ).fetchone():
            return "license_review", arg
    if "license_review" in subjects:
        return ("license_review", arg) if arg else None
    if "calculate_tco" in subjects:
        return "calculate_tco", arg or str(period)
    if "compare_capabilities" in subjects:
        return "compare_capabilities", arg or str(period)
    if "review_links" in subjects and (
        not arg or has(r"связ\w*.*подтверж|подтверж\w* связ")
    ):
        return ("review_links", environment) if environment else None
    if not arg:
        if environment and (
            "incident_timeline" in subjects
            or has(r"событ|затрон|доказ|причин|восстановл|хронолог|лент")
        ):
            return "incident_timeline", environment
        return None
    if not entity_kind and has(
        r"\bполя (?:переда|есть|содерж|вход)|состав (?:запроса|ответа|потока)"
    ):
        return "describe_flow", arg
    if entity_kind is None and not has(r"\bпол[еяю]\b|атрибут|реквизит|field"):
        exact = c.execute(
            f"""select id from {visible(user, "systems")} where lower(id)=lower(%s) or lower(data->>'name')=lower(%s) order by id limit 2""",
            (arg, arg),
        ).fetchall()
        if len(exact) == 1:
            arg = exact[0]["id"]
            entity_kind = "system"
    if (
        entity_kind == "field"
        or (
            user in field_roles
            and c.execute(
                f"select 1 from {visible(user, 'fields')} where id=%s or data->>'path'=%s limit 1",
                (arg, arg),
            ).fetchone()
        )
        or has(r"\b(пол[еяю]|атрибут|реквизит|field)")
        or (not entity_kind and re.search(r"[a-z][A-Z]", arg))
    ):
        upstream, downstream = directions
        if not downstream and has(r"трассиров|прослед|отслед|путь"):
            return "trace_field", arg
        if upstream and downstream:
            return None
        if (
            not upstream
            and not downstream
            and user in field_roles
            and not has(r"есть ли|существует|присутствует|exists")
        ):
            # A bare field with just one confirmed direction defaults to that direction.
            relation = c.execute(
                f"""select exists(select 1 from {visible(user, "mapping")} where src=f.id) as outgoing,
                exists(select 1 from {visible(user, "mapping")} where dst=f.id) as incoming
                from {visible(user, "fields")} f where f.id=%s or f.data->>'path'=%s limit 2""",
                (arg, arg),
            ).fetchall()
            if (
                len(relation) == 1
                and relation[0]["outgoing"]
                and not relation[0]["incoming"]
            ):
                return "impact_analysis", arg
        return (
            "impact_analysis"
            if downstream or not upstream and has(r"несуществующ|неизвестн")
            else "trace_field"
        ), arg
    if "incident_timeline" in subjects:
        if has(r"влияни|завис|затрон") and not has(r"доказ|причин"):
            return "service_impact", arg
        return ("incident_timeline", environment) if environment else None
    if (
        entity_kind == "flow"
        or c.execute(
            f"select 1 from {visible(user, 'flows')} where id=%s or data->>'local_code'=%s limit 1",
            (arg, arg),
        ).fetchone()
    ):
        return "describe_flow", arg
    if (
        not entity_kind
        and ("describe_flow" in subjects or has(r"\bпоток[ауе]\b|\bмаршрут[ауе]\b"))
        and has(r"\bшаг|поток|маршрут|flow")
        and not has(r"\bне\s+(?:поток|маршрут)")
    ):
        return "describe_flow", arg
    if has(r"статус|доступност|работает ли|status|health") and not has(r"карточк"):
        return ("system_health", arg) if environment else None
    if has(r"зависим|зависит|затрон|depends|dependenc"):
        return ("dependencies", arg) if environment else None
    if (
        has(r"систем|карточк|владел|назначен|команд|каталог|owner|system")
        or entity_kind == "system"
    ):
        if has(r"интеграц|обмен|поток|interfac|flows") and not has(
            r"\bне\s+(?:поток|обмен|интеграц)|владел"
        ):
            return "system_flows", arg
        return "search_catalog", arg
    if "describe_flow" in subjects:
        return "describe_flow", arg
    if c.execute(
        f"select 1 from {visible(user, 'systems')} where id=%s", (arg,)
    ).fetchone():
        return "search_catalog", arg
    return None


def operations(c, tool, q, env):
    require(env in {"PROD", "TEST", "DEV"}, "Укажите окружение", 422)
    facts = []
    gap = "Нет подтверждённых наблюдений в выбранной среде."
    rows = c.execute(
        """select * from instances where system=%s and environment=%s order by id limit 11""",
        (q, env),
    ).fetchall()
    for row in rows[:10]:
        link = "/monitoring?env=" + env
        if tool == "system_health":
            signal = c.execute(
                """select i.id,i.occurred,e.up,e.source,now() as at_time from incident i
            join incident_evidence e on i.id=e.event_id where i.instance=%s and i.environment=%s and e.up is not null
            order by i.occurred desc,i.id desc limit 1""",
                (row["id"], env),
            ).fetchone()
            status = (
                recorded_signal(row, signal, signal["at_time"])["availability"]
                if signal
                else "Нет актуальных данных"
            )
            evidence = (
                f" · {signal['occurred'].isoformat()} · {signal['source']}"
                if signal
                else ""
            )
            facts.append([f"{q} · {row['id']} · {env} · {status}{evidence}", link])
            gap = "Последняя проверка эксплуатации. Статус не доказывает причину инцидента."
        else:
            result = impact(c, row["id"], env)
            for path in result["paths"][:20]:
                facts.append(
                    [
                        " → ".join(path["path"])
                        + " · "
                        + path["service"]
                        + " · "
                        + path["evidence"],
                        link,
                    ]
                )
            if facts:
                gap = "Возможное влияние по зарегистрированным зависимостям. Нарушение не подтверждено."
            if result["truncated"] or len(result["paths"]) > 20:
                gap = "Показана часть путей. " + gap
    if len(rows) > 10:
        gap = "Первые 10 экземпляров. " + gap
    return facts, gap
