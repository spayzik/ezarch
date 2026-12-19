import os
from urllib.parse import urlencode

import httpx
from fastapi import Header
from pydantic import BaseModel, ConfigDict, Field

from . import assignments, documents
from .core import event, field_roles, require, roles, tx, visible
from .jobs import enqueue
from .lineage import walk
from .monitoring import timeline
from .portfolio import report

technical = field_roles
finance = ["finance", "director"]
permissions = {
    "search_catalog": roles,
    "search_documents": documents.READERS,
    "describe_flow": roles,
    "trace_field": technical,
    "impact_analysis": technical,
    "compare_capabilities": finance,
    "calculate_tco": finance,
    "license_review": finance,
    "incident_timeline": ["architect", "ops"],
    "propose_change": ["analyst"],
}


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=160)


class Question(Arguments):
    tool: str = ""


def tools(user):
    return [k for k, v in permissions.items() if user in v]


def choose(user, text):
    url = os.getenv("LLM_URL")
    model = os.getenv("LLM_MODEL")
    if not url or not model:
        raise ValueError("Нет модели")
    definitions = [
        {
            "type": "function",
            "function": {"name": k, "parameters": Arguments.model_json_schema()},
        }
        for k in tools(user)
    ]
    response = httpx.post(
        url.rstrip("/") + "/chat/completions",
        json={
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "Выбери один инструмент. query — только код шага, имя поля или системы, для инцидента PROD либо TEST.",
                },
                {"role": "user", "content": text},
            ],
            "tools": definitions,
            "tool_choice": "required",
            "max_tokens": 150,
            "temperature": 0,
        },
        timeout=8,
        trust_env=False,
    )
    response.raise_for_status()
    call = response.json()["choices"][0]["message"]["tool_calls"][0]["function"]
    return call["name"], Arguments.model_validate_json(call["arguments"]).query


def execute(c, user, tool, q):
    require(tool in tools(user))
    rev = c.execute("select rev from org for share").fetchone()["rev"]
    event(c, user, "assistant", {"tool": tool, "rev": rev})
    facts = []
    gap = "Нет подтверждённых данных"
    if tool == "search_catalog":
        for r in c.execute(
            f"select data from {visible(user, 'systems')} where strpos(lower(data::text),lower(%s))>0 or id in (select system_id from aliases where strpos(lower(alias),lower(%s))>0) limit 10",
            (q, q),
        ):
            s = r["data"]
            facts.append(
                [
                    s["name"] + " · " + s["purpose"] + " · " + s["owner_group"],
                    "/systems/" + s["external_id"],
                ]
            )
        gap = "SLA и фактическую доступность из этой карточки определить нельзя"
    elif tool == "search_documents":
        facts = [
            [
                f"{r['system_id']} · {r['title']} · {r['snippet']}",
                "/documents/" + str(r["id"]),
            ]
            for r in documents.search(c, user, q)
        ]
        gap = "Фрагменты предоставлены авторами документов. Сверьте сведения с опубликованным реестром."
    elif tool == "describe_flow":
        rows = c.execute(
            f"select data from {visible(user, 'flows')} where data->>'local_code'=%s or id=%s limit 10",
            (q, q),
        ).fetchall()
        for r in rows:
            f = r["data"]
            people = (
                assignments.current(c, f["interaction_id"])
                if user in roles[1:5]
                else []
            )
            lead = " · Ответственный: " + people[0]["display_name"] if people else ""
            facts.append(
                [
                    f"{f['sender']} → {f['receiver']} · команда {f['owner_group']}{lead}",
                    "/integrations/"
                    + f["interaction_id"]
                    + "?flow="
                    + f["external_id"],
                ]
            )
        gap = "Для публикации нужны решения отправителя и получателя. Ответственный за обмен не заменяет их подписи."
    elif tool in ("trace_field", "impact_analysis"):
        hits = c.execute(
            f"select id from {visible(user, 'fields')} where lower(data->>'path')=lower(%s) order by id limit 11",
            (q,),
        ).fetchall()
        seen = set()
        truncated = len(hits) > 10
        for hit in hits[:10]:
            paths = walk(
                c,
                hit["id"],
                rev,
                "downstream" if tool == "impact_analysis" else "both",
                user,
            )
            truncated = truncated or paths["truncated"]
            for path in paths["paths"]:
                step = path["steps"][-1]
                key = step["rule"]["external_id"]
                if key in seen:
                    continue
                seen.add(key)
                a, b = step["source"], step["target"]
                link = "/contracts?" + urlencode(
                    {"flow": b["flow_id"], "revision": rev}
                )
                facts.append(
                    [
                        f"{a['flow_id']} · {a['path']} → {b['flow_id']} · {b['path']} · {step['rule']['rule']} · v{b['contract_version']}",
                        link,
                    ]
                )
        gap = "Дальнейшая передача и последствия изменения формата не подтверждены"
        if truncated or len(facts) > 20:
            gap = "Показана часть пути. " + gap
        facts = facts[:20]
    elif tool in ("calculate_tco", "compare_capabilities", "license_review"):
        d = report(c)
        if tool == "calculate_tco":
            facts = (
                [[f"План 2026 без НДС · {d['total']} ₽", "/portfolio"]]
                if d["total"] is not None
                else []
            )
            gap = "Фактические расходы и полный TCO неизвестны"
        elif tool == "compare_capabilities":
            facts = [
                [x["capability"] + " · " + ", ".join(x["systems"]), "/portfolio"]
                for x in d["overlaps"]
            ]
            gap = "Взаимозаменяемость не подтверждена"
        elif d["estimate"]:
            e, t = d["estimate"], d["terms"]
            facts = [
                [
                    f"{t['contract']} · {e['seats']} × {t['annual_unit_price_rub']} = {e['potential']} ₽ · подтверждено {e['confirmed']} ₽",
                    "/portfolio",
                ]
            ]
            gap = "Потенциал требует проверки условий"
    elif tool == "incident_timeline":
        facts = [
            [
                x["classification"] + " · " + x["fact"],
                "/monitoring?" + urlencode({"env": q.upper(), "event": x["id"]}),
            ]
            for x in timeline(c, q.upper())
        ]
    elif tool == "propose_change":
        from .discovery import sync

        added = sync(c, "assistant", {"source": user, "proposal": q, "revision": rev})
        facts = [
            [
                "Предложение передано на сверку"
                if added
                else "Предложение уже зарегистрировано",
                "/review",
            ]
        ]
        gap = "Требуется проверка аналитиком"
    return {"revision": rev, "facts": facts, "gap": gap, "tool": tool}


def run(user, data):
    tool, q = data["tool"], data["query"]
    if not tool:
        try:
            tool, q = choose(user, q)
        except (ValueError, KeyError, IndexError, httpx.HTTPError, TypeError):
            return {
                "error": "Модель не ответила или не настроена. Выберите инструмент вручную."
            }
    with tx() as c:
        return execute(c, user, tool, q)


def register(api, User, DB):
    @api.get("/assistant")
    def config(user=User):
        return {
            "tools": tools(user),
            "configured": bool(os.getenv("LLM_URL") and os.getenv("LLM_MODEL")),
        }

    @api.post("/assistant")
    def ask(
        question: Question,
        idempotency_key: str | None = Header(default=None),
        user=User,
        c=DB,
    ):
        require(not question.tool or question.tool in tools(user))
        return enqueue(
            c, user, "assistant", {"assistant": question.model_dump()}, idempotency_key
        )
