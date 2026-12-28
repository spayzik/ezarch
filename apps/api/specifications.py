"""Operational metadata and conservative comparison of an explicitly chosen schema."""

import json
from typing import Annotated, Literal

from fastapi import Header
from pydantic import BaseModel, ConfigDict, Field

from .compatibility import assess
from .core import draft, require, roles
from .systems import current_base

Short = Annotated[str, Field(max_length=180)]
Note = Annotated[str, Field(max_length=1500)]


class FlowDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    pattern: Literal[
        "", "REST", "SOAP", "Kafka", "queue", "file", "batch", "event", "database"
    ] = ""
    timing: Literal["", "sync", "async"] = ""
    frequency: Short = ""
    service_level: Short = ""
    retry_policy: Note = ""
    error_handling: Note = ""
    intermediary: Short = ""
    status: Literal["", "design", "live", "retired"] = ""


class AttributeDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    business_name: Short = ""
    constraints: Note = ""
    value_source: Short = ""
    default_value: Short = ""
    dictionary: Short = ""
    comment: Note = ""
    classification: Literal["", "public", "internal", "confidential", "restricted"] = ""


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=1048576, min_length=2)
    component: str = Field(default="", max_length=180)


def parse_schema(body):
    def unique(items):
        data = dict(items)
        require(len(items) == len(data), "В схеме повторяются ключи", 422)
        return data

    require(len(body.text.encode()) <= 1048576, "Размер файла превышает 1 МБ", 413)
    try:
        schema = json.loads(body.text, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        require(False, "Проверьте синтаксис JSON", 422)
    require(isinstance(schema, dict), "Укажите объект JSON Schema", 422)
    if "openapi" in schema:
        components = schema.get("components")
        available = components.get("schemas") if isinstance(components, dict) else None
        require(
            isinstance(available, dict) and body.component in available,
            "Укажите имя схемы из components.schemas",
            422,
        )
        schema = available[body.component]
    require(
        isinstance(schema, dict) and isinstance(schema.get("properties"), dict),
        "Нужна объектная схема с properties",
        422,
    )
    require(len(schema["properties"]) <= 5000, "Разделите схему на части", 422)
    required = schema.get("required", [])
    require(
        isinstance(required, list)
        and all(isinstance(k, str) and k in schema["properties"] for k in required),
        "Проверьте required и имена свойств",
        422,
    )
    items = []
    for name, p in schema["properties"].items():
        require(
            0 < len(name) <= 256 and isinstance(p, dict),
            "Проверьте названия и описания полей",
            422,
        )
        t = p.get("type")
        nullable = p.get("nullable", False)
        if isinstance(t, list) and len(t) == 2 and "null" in t:
            nullable = True
            t = next((v for v in t if v != "null"), None)
        require(
            t in ("string", "integer", "number", "boolean")
            and isinstance(nullable, bool)
            and not set(p).intersection(
                {"$ref", "anyOf", "oneOf", "allOf", "not", "if", "then", "else"}
            ),
            "Выберите плоскую схему с простыми типами без ссылок",
            422,
        )
        items.append(
            {
                "path": name,
                "type": t,
                "required": name in required,
                "nullable": nullable,
            }
        )
    return items


def register(api, User, DB):
    def update(c, user, revision, table, code, details):
        require(user == "analyst")
        base = current_base(c, revision)
        row = c.execute(f"select data from {table} where id=%s", (code,)).fetchone()
        require(row, "Объект не найден", 404)
        item = row["data"]
        for key, value in details.model_dump(exclude_unset=True).items():
            if value or key in item:
                item[key] = value
        return draft(c, user, [[table, item]], base)

    @api.post("/flows/{code}/details")
    def update_flow(
        code: str, details: FlowDetails, if_match: str = Header(), user=User, c=DB
    ):
        return update(c, user, if_match, "flows", code, details)

    @api.post("/fields/{code}/details")
    def update_field(
        code: str, details: AttributeDetails, if_match: str = Header(), user=User, c=DB
    ):
        return update(c, user, if_match, "fields", code, details)

    @api.post("/flows/{code}/compare-schema")
    def compare_schema(code: str, body: Schema, user=User, c=DB):
        require(user in roles[1:5])
        rev = c.execute("select rev from org for share").fetchone()
        require(
            rev and c.execute("select 1 from flows where id=%s", (code,)).fetchone(),
            "Поток не найден",
            404,
        )
        fields = parse_schema(body)
        old = [
            row["data"]
            for row in c.execute(
                "select data from fields where flow=%s order by id", (code,)
            )
        ]
        ids = {row["path"]: row["external_id"] for row in old}
        for item in fields:
            item["external_id"] = ids.get(item["path"], None)
        additions = [item["path"] for item in fields if item["external_id"] is None]
        for item in fields:
            if item["external_id"] is None:
                item["external_id"] = "new:" + item["path"]
                while item["external_id"] in ids.values():
                    item["external_id"] = "new:" + item["external_id"]
        return {
            "revision": rev["rev"],
            "incoming": len(fields),
            "added": additions,
            "risks": assess(old, fields),
        }
