"""Small, read-only intent resolver. Entity names are never spell corrected."""

import re
from difflib import get_close_matches
from urllib.parse import quote, urlencode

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


def qualified_missing_field(c, user, terms, environment):
    """Distinguish a missing name from a field that belongs to a different step."""
    rows = c.execute(
        f"""select hint.field from (values (%s::text,%s::text),(%s,%s)) hint(field,step)
       join {visible(user, "flows")} f on hint.step in (f.id,f.data->>'local_code')
       where (%s::text is null or f.data->>'environment'=%s)
       and not exists(select 1 from {visible(user, "fields")} x
         where x.id=hint.field or lower(x.data->>'path')=lower(hint.field))
       and not exists(select 1 from {visible(user, "flows")} other
         where hint.field in (other.id,other.data->>'local_code'))
       limit 2""",
        (terms[0], terms[1], terms[1], terms[0], environment, environment),
    ).fetchall()
    return rows[0]["field"] if len(rows) == 1 else None


def step_code(text):
    # Normalize lookalike Cyrillic letters only in an explicitly named local step.
    m = re.search(r"\bшаг\w*\s+([авсекмнортху]\d{1,5})\b", text, re.IGNORECASE)
    return (
        m[1].upper().translate(str.maketrans("АВСЕКМНОРТХУ", "ABCEKMHOPTXY"))
        if m
        else None
    )


def finance_system(c, user, name):
    # Resolve exact visible names only. A shortened or ambiguous name must not
    # expand the request to the entire portfolio.
    domains = allowed_domains(c, user)
    rows = c.execute(
        """select id from systems where (id=%s or lower(data->>'name')=lower(%s))
        and (%s::text[] is null or data->>'domain'=any(%s)) order by id=%s desc limit 2""",
        (name, name, domains, domains, name),
    ).fetchall()
    return rows[0]["id"] if len(rows) == 1 or rows and rows[0]["id"] == name else name


def field_in_flow(c, user, terms, environment):
    """Match the field only against a visible step or one of its two systems."""
    rows = c.execute(
        f"""select p.id from {visible(user, "fields")} p join {visible(user, "flows")} f on f.id=p.flow
        join {visible(user, "systems")} sender on sender.id=f.sender
        join {visible(user, "systems")} receiver on receiver.id=f.receiver
        where exists(
            select 1 from (values (%s::text,%s::text),(%s,%s)) as hint(field,context)
            where hint.field in (p.id,p.data->>'path')
              and hint.context in (f.id,f.data->>'local_code',f.sender,f.receiver,
                                    sender.data->>'name',receiver.data->>'name'))
        and (%s::text is null or f.data->>'environment'=%s) limit 2""",
        (terms[0], terms[1], terms[1], terms[0], environment, environment),
    ).fetchall()
    return rows[0]["id"] if len(rows) == 1 else None


def field_from_source_step(c, user, terms, environment):
    """The named step can describe the origin of the requested target field.

    Follow only published, visible mappings within the same environment.
    Multiple destinations must not resolve to an arbitrary field.
    """
    fields, flows, rules = (
        visible(user, kind) for kind in ("fields", "flows", "mapping")
    )
    rows = c.execute(
        f"""select distinct target.id
        from {rules} m
        join {fields} target on m.dst=target.id
        join {fields} origin on m.src=origin.id
        join {flows} source_step on source_step.id=origin.flow
        join {flows} destination on destination.id=target.flow
        where exists (
            select 1 from (values (%s::text,%s::text),(%s,%s)) as hint(field,step)
            where hint.field in (target.id,target.data->>'path')
              and hint.step in (source_step.id,source_step.data->>'local_code')
        ) and source_step.data->>'environment'=destination.data->>'environment'
          and (%s::text is null or source_step.data->>'environment'=%s)
        limit 2""",
        (terms[0], terms[1], terms[1], terms[0], environment, environment),
    ).fetchall()
    return rows[0]["id"] if len(rows) == 1 else None


def flow_and_system(c, user, terms, environment):
    """A suggested endpoint is a hypothesis, never a filter on the actual route."""
    rows = c.execute(
        f"""select f.id from {visible(user, "flows")} f
       where (%s::text is null or f.data->>'environment'=%s) and exists (
        select 1 from (values (%s::text,%s::text),(%s,%s)) hint(step,system)
        join {visible(user, "systems")} s on hint.system in (s.id,s.data->>'name')
        where hint.step in (f.id,f.data->>'local_code')) limit 2""",
        (environment, environment, terms[0], terms[1], terms[1], terms[0]),
    ).fetchall()
    return rows[0]["id"] if len(rows) == 1 else None


def system_by_name(c, user, text):
    # Only an exact visible name in the object position can supply an ID.
    name = re.search(
        r"(?i:\b(?:систем[аыуеой]*|ИС|приложени[еяю]|покажи|найти|посмотреть|найди))\s+([А-ЯЁ][а-яА-ЯёЁ .-]{1,149}?)(?=\s+(?i:из каталога|из реестра|в справочнике)|[?,!.]*$)",
        text.strip(),
    )
    if not name:
        return None
    rows = c.execute(
        f"""select id from {visible(user, "systems")}
      where lower(data->>'name')=lower(%s) limit 2""",
        (name[1].rstrip(" ."),),
    ).fetchall()
    return rows[0]["id"] if len(rows) == 1 else None


def asks_field_type(text):
    return bool(
        re.search(
            r"\bтип(?:а|у|е|ом|ы)?\b|\bформат(?:а|у|е|ом)?\b|\bdata type\b",
            text,
            re.IGNORECASE,
        )
    )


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
        r'[«"]([^»"]+)[»"]|(?:маркер\w*|слов\w*|фраз\w*|термин\w*|запросу|проект(?:а|е|у|ом)?)\s+([\w.-]+)',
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
                r"(?i:\b(?:документ\w*|материал\w*|инструкци\w*|регламент\w*|сведени\w*|фрагмент\w*)\s*:?\s+(?:(?:про|о|об)\s+)?)([А-ЯЁA-Z][\w-]+)(?=[?.,!]|\s+и\b|$)",
                text,
            )
            if title:
                keyword = title[1]
        if not keyword:
            mention = re.search(
                r"(?i:\b(?:встречается|упоминается|упомянут\w*|содержится|написано про)\s+)([А-ЯЁA-Z][\w-]+)(?=[?.,!]|$)",
                text,
            )
            keyword = mention[1] if mention else None
        if not keyword:
            topic = re.search(
                r"(?i:\b(?:про|об?)\s+)([А-ЯЁA-Z][\w-]+)(?=\s+в\s+|[?.!]|$)", text
            )
            keyword = topic[1] if topic else None
        if keyword:
            return "search_documents", keyword
        return None
    if "search_processes" in subjects:
        name = marker(text) or arg
        if not name:
            match = re.search(
                r"процесс(?:а|у|е|ом|ах|ов|ам|ы)?\s+(.+)", text, re.IGNORECASE
            )
            name = match[1].strip(" .?!") if match else None
        return ("search_processes", name) if name else None
    if (
        user in field_roles
        and arg
        and has(r"пут[ьи] данных|цепочк\w* преобразован")
        and not subjects
    ):
        return ("impact_analysis" if directions[1] else "trace_field"), arg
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
        # A mapping noun alone does not override the direction inferred from
        # the user's action. A request to inspect the rule defaults to lineage.
        if not downstream and (
            asks_field_type(t)
            or has(r"трассиров|прослед|отслед|путь|преобразован|маппинг|мэппинг")
        ):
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
        if has(r"влия|завис|затрон|пострада") and not has(r"доказ|причин"):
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
    if entity_kind == "system" and (
        has(r"интегрирован|связан|связывает|взаимодейств|обменива")
        or has(r"карт[уеы]")
        and has(r"зависим|поток|связ")
    ):
        return "system_flows", arg
    if has(r"зависим|зависит|затрон|depends|dependenc"):
        return ("dependencies", arg) if environment else None
    if (
        has(
            r"систем|справочник|паспорт|карточк|владел|назначен|команд|каталог|домен|owner|system|domain"
        )
        or entity_kind == "system"
    ):
        if has(r"интегр|обмен|поток|interfac|flows") and not has(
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


def collection(text, subjects):
    """Recognize unscoped questions that can be answered without an entity ID."""
    t = normalize(text)
    if subjects == {"review_links"} and re.search(r"очеред|проверк", t):
        return "review_links", "pending", None
    if subjects == {"license_review"}:
        days = re.search(r"\b(\d{1,3})\s*(?:дней|дня|день|суток)\b", t)
        if days and re.search(r"заканч|заверш|истека|истеч|продл|оканч|оконч", t):
            return "license_review", "renewals", int(days[1])
        if re.search(
            r"сэконом|экономи|сокра[тщ]|резерв\w*.*лиценз", t
        ) and not re.search(r"\b(договор|мест|лицензи(?:я|ю|ей|и по))\b", t):
            return "license_review", "savings", None
    if (
        (not subjects or subjects == {"search_catalog"})
        and re.search(r"систем|\bис\b|карточ", t)
        and re.search(
            r"(?:нет|без|отсутств\w*|не назнач\w*|не указан\w*)\s+(?:ответствен|владель|команд)",
            t,
        )
    ):
        return "search_catalog", "owners", None
    if (
        subjects == {"describe_flow"}
        and re.search(r"измен|обнов|добав", t)
        and re.search(r"за\s+(?:последн\w*\s+)?месяц\b", t)
    ):
        return "system_flows", "recent", None
    return None


def owner_gaps(c, user):
    rows = c.execute(f"""select id,data->>'name' as name from {visible(user, "systems")} s
                where s.data->>'lifecycle' is distinct from 'archived'
                and nullif(btrim(s.data->>'owner_group'),'') is null
                order by name,id limit 21""").fetchall()
    facts = [
        [
            f"{x['name']} · не назначена команда владельца",
            "/systems/" + quote(x["id"], safe=""),
        ]
        for x in rows[:20]
    ]
    gap = "Проверены команды владельцев действующих систем. Персональные назначения учитываются отдельно."
    if not facts:
        gap = "Среди доступных действующих систем карточек без команды владельца не найдено."
    return facts, ("Первые 20 систем. " if len(rows) > 20 else "") + gap


def recent_flows(c, user, environment):
    # A contract snapshot alone is not evidence that the route changed.
    require(user in ("analyst", "architect", "sender", "receiver"))
    rows = c.execute(
        f"""
        with edits as (
            select d->1->>'external_id' id, max(ch.published_at) changed
            from changes ch cross join lateral jsonb_array_elements(ch.body) d
            where ch.status='published' and ch.published_at between now()-interval '1 month' and now()
              and d->>0='flows' group by 1
        )
        select f.id, f.data, e.changed from edits e join {visible(user, "flows")} f on f.id=e.id
        where (%s::text is null or f.data->>'environment'=%s)
        order by e.changed desc,f.id limit 21""",
        (environment, environment),
    ).fetchall()
    facts = []
    for row in rows[:20]:
        flow = row["data"]
        facts.append(
            [
                f"{flow['interaction_name']} · {flow['sender']} → {flow['receiver']} · {flow['environment']} · {row['changed'].isoformat()}",
                "/integrations/"
                + quote(flow["interaction_id"], safe="")
                + "?"
                + urlencode({"flow": row["id"]}),
            ]
        )
    gap = "Публикации за месяц до даты ответа, включая новые потоки. Изменения только состава полей не включены."
    if not facts:
        gap = (
            "За последний месяц не найдено опубликованных изменений доступных потоков."
        )
    return facts, ("Первые 20 потоков. " if len(rows) > 20 else "") + gap


def contractor_question(text):
    return bool(
        re.search(r"зависим|зависит|зависи[мт]|dependen", text, re.IGNORECASE)
        and re.search(r"подрядчик|поставщик|contractor|vendor\b", text, re.IGNORECASE)
    )


def needs_finance_scope(text, subject, has_object):
    """A missing selector must never become an all-portfolio calculation.

    The finance tool accepts a year and system/contract only. An explicit but
    unsupported dimension cannot be silently discarded, even with a valid ID.
    """
    t = text.casefold().replace("ё", "е")
    # A hyphenated external code is a selector, not a financial dimension.
    t = re.sub(r"\b[a-z][a-z0-9]*(?:[-._][a-z0-9]+)+\b", "", t)
    if subject == "license_review" and has_object and contractor_question(text):
        return False
    if re.search(
        r"\b(?:подразделен|департамент|отдел(?:а|у|е|ом)?\b|бизнес[- ]единиц|домен|"
        r"поставщик|подрядчик|филиал|проект\w*\b|регион|квартал|полугод|месяц|"
        r"department|supplier|vendor|division|domain|quarter|month)",
        t,
    ):
        return True
    if has_object:
        return False
    if re.search(
        r"\b(?:одн(?:у|ой|ого|ому|ом|о|а|им)|единственн\w*|конкретн\w*|выбранн\w*|отдельн\w*)\s+"
        r"(?:\w+\s+){0,2}(?:приложен|систем|ис\b|сервис|договор|контракт|лиценз)|"
        r"\b(?:код|название|номер)\b.{0,30}(?:не\s+указ|неизвест|позже)|"
        r"\b(?:не указ\w*|не назва\w*|уточн\w* позже|без названия)\b",
        t,
    ):
        return True
    if subject != "calculate_tco":
        return False
    # Legacy clients send a bare metric and the selected year. Only accept
    # a closed vocabulary here, never strip a possible missing object name.
    words = re.findall(r"[а-яa-z0-9]+", t)
    if re.search(r"\b(?:план|бюджет|расходы|затраты|tco)\b", t) and all(
        word
        in {
            "какой",
            "каков",
            "какие",
            "на",
            "за",
            "план",
            "бюджет",
            "расходы",
            "затраты",
            "tco",
            "контекст",
            "год",
            "году",
            "годовой",
            "без",
            "ндс",
            "в",
            "рублях",
        }
        or re.fullmatch("20[0-9]{2}", word)
        for word in words
    ):
        return False
    return not re.search(
        r"\b(?:портфел|совокупн|всех\b|всем\b|все\b|всего\b|общ(?:ая|ие|ий|ую|их|ему|его)\b|"
        r"суммарн|целиком|итого\b|всему\b|весь\b|бюджет ит\b|total\b|portfolio\b)",
        t,
    )
