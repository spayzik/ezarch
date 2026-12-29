"""Generate one short, constrained description of a verified mapping.

The model sees only the relation shape. Object values, transformation rules and
documents are substituted on the server and never appear in the model prompt.
"""

import json
import os
import re
import time

import httpx

PROMPT = "Сформулируй одно предложение на русском. SOURCE — поле отправителя. TARGET — поле получателя. Применяется правило RULE. Не изменяй метки."
GRAMMAR = r'''root ::= origin | destination
origin ::= "Значение поля SOURCE " ("передаётся" | "поступает") " в поле TARGET" rule
destination ::= "Поле TARGET " ("получает значение из поля SOURCE" | "заполняется из поля SOURCE") rule
rule ::= (" по правилу " | " с применением правила ") "RULE."'''
CHECK = re.compile(
    r"(?:Значение поля SOURCE (?:передаётся|поступает) в поле TARGET|Поле TARGET (?:получает значение из поля SOURCE|заполняется из поля SOURCE)) (?:по правилу|с применением правила) RULE\."
)


def generate(mapping, complete, timeout):
    url, model = os.getenv("LLM_URL"), os.getenv("LLM_MODEL")
    if not url or not model:
        return {"status": "unavailable"}
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": "SOURCE → RULE → TARGET"},
        ],
        "temperature": 0,
        "max_tokens": 64,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if os.getenv("LLM_FORMAT") == "llama-index":
        payload["grammar"] = GRAMMAR
    started = time.monotonic()
    try:
        r = complete(
            url.rstrip("/") + "/chat/completions",
            json=payload,
            timeout=timeout,
            trust_env=False,
        )
        r.raise_for_status()
        data = r.json()
        answer = data["choices"][0]["message"]["content"].strip()
        if not CHECK.fullmatch(answer):
            return {"status": "unverified"}
        text = re.sub(
            r"SOURCE|TARGET|RULE", lambda match: "«" + mapping[match[0]] + "»", answer
        )
        usage = data.get("usage") or {}
        return {
            "status": "generated",
            "text": text,
            "link": mapping["link"],
            "elapsed_ms": round((time.monotonic() - started) * 1000),
            "tokens": {
                k: usage[k]
                for k in ("prompt_tokens", "completion_tokens")
                if type(usage.get(k)) is int
            },
        }
    except httpx.TimeoutException:
        return {"status": "timeout"}
    except (
        httpx.HTTPError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        json.JSONDecodeError,
    ):
        return {"status": "unavailable"}
