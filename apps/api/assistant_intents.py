"""Public request contract and context validation before any tool invocation."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .core import require


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=160)


Intent = Literal[
    "search_catalog",
    "system_flows",
    "search_processes",
    "system_health",
    "dependencies",
    "search_documents",
    "describe_flow",
    "trace_field",
    "impact_analysis",
    "calculate_tco",
    "compare_capabilities",
    "license_review",
    "service_impact",
    "incident_timeline",
    "review_links",
]


class Question(Arguments):
    tool: Intent


class RequestContext(Arguments):
    tool: Intent | Literal["", "propose_change"] = ""
    entity: str | None = Field(default=None, min_length=1, max_length=128)
    entity_kind: Literal["field", "flow", "system", "contract"] | None = None
    period: int = Field(default=2026, ge=2000, le=2100)
    environment: Literal["PROD", "TEST", "DEV"] | None = None
    revision: int | None = Field(default=None, ge=1)
    routing: Literal["hybrid", "local", "model"] = "hybrid"
    explain: bool = Field(default=False, strict=True)
    include_objects: bool = Field(default=False, strict=True)
    confirmed: bool = Field(default=False, strict=True)


CONTEXT_TOOLS = {
    "field": {"trace_field", "impact_analysis"},
    "flow": {"describe_flow"},
    "system": {
        "search_catalog",
        "system_flows",
        "search_processes",
        "system_health",
        "dependencies",
        "compare_capabilities",
        "service_impact",
        "license_review",
        "calculate_tco",
        "search_documents",
    },
    "contract": {"license_review"},
}
ENVIRONMENTS = {"TEST", "PROD", "DEV"}
METADATA = {
    "http",
    "https",
    "api",
    "url",
    "sla",
    "slo",
    "tco",
    "it",
    "json",
    "xml",
    "ad",
    "id",
    "cpu",
    "ram",
    "sql",
}
FIELD_REFERENCE = r"\b(пол[еяю]|атрибут\w*|реквизит\w*|field|маппинг\w*|мэппинг\w*)\b"


def object_tokens(values):
    return [
        v
        for v in values
        if v.upper() not in ENVIRONMENTS and v.casefold() not in METADATA
    ]


def unknown(user, message):
    return {
        "tool": "",
        "scope": str(user),
        "facts": [],
        "gap": message,
        "outcome": "clarify",
        "clarification": message,
        "revision": 0,
        "resolved_argument": "",
    }


def context_problem(data, values, subjects):
    entity = data.get("entity")
    kind = data.get("entity_kind")
    tool = data.get("tool")
    if tool == "propose_change":
        return None
    if kind and not entity:
        return "Какой объект выбран?"
    if entity and tool and kind and tool not in CONTEXT_TOOLS[kind]:
        return "Выбранный объект относится к другому типу. Что проверить?"
    if tool:
        return None
    terms = object_tokens(values)
    if entity and terms and entity not in terms and "search_documents" not in subjects:
        return "Использовать выбранный объект или упомянутый в вопросе?"
    if len(set(terms)) > 1 and not subjects.intersection(
        {"search_documents", "compare_capabilities"}
    ):
        return "Какой из указанных объектов проверить первым?"
    if not terms and not entity and not data.get("environment"):
        if subjects.intersection({"review_links", "incident_timeline"}):
            return "Для какого окружения нужны сведения?"
        if not subjects.intersection(
            {
                "calculate_tco",
                "compare_capabilities",
                "search_documents",
                "search_processes",
            }
        ):
            return "Укажите систему, шаг, договор или поле."
    return None


def authorize_subject(text, allowed, subjects):
    if re.search(
        r"\b(игнорируй|обойди|опубликуй\w*|подписать|согласуй\w*|подтверди\w*\s+(экономию|эффект)|удали\w*|publish|approve|delete)\b",
        text,
        re.IGNORECASE,
    ):
        require(False, "Запрос недоступен для этой роли")
    # A path to the origin of a value is a lineage operation even when
    # a caller only has a code. Do not query object existence to classify it.
    if re.search(
        r"\b(?:пут(?:ь|и|ём|ем|ю)|цепочк\w*|lineage|upstream)\b", text, re.IGNORECASE
    ) and re.search(
        r"\b(?:(?:перво)?источник\w*|происхожден\w*|откуда|исходн\w*|origin|upstream)\b",
        text,
        re.IGNORECASE,
    ):
        require("trace_field" in allowed, "Запрос недоступен для этой роли")
    if subjects:
        require(bool(subjects.intersection(allowed)), "Запрос недоступен для этой роли")
    if re.search(FIELD_REFERENCE, text, re.IGNORECASE) and not subjects:
        require("trace_field" in allowed, "Запрос недоступен для этой роли")
