"""Operational metadata and conservative comparison of an explicitly chosen schema."""

from typing import Annotated, Literal

from fastapi import Header
from pydantic import BaseModel, ConfigDict, Field

from .compatibility import assess
from .core import draft, require, roles
from .schema_walk import project_schema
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

    direction: Literal["request", "response", "conservative"] = "conservative"
    reference_text: str | None = Field(default=None, max_length=1048576)
    reference_component: str = Field(default="", max_length=180)


def parse_schema(body):
    return project_schema(body.text, body.component, body.direction)[0]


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
        fields, unknown, blocked = project_schema(
            body.text, body.component, body.direction
        )
        old = [
            row["data"]
            for row in c.execute(
                "select data from fields where flow=%s order by id", (code,)
            )
        ]
        if body.reference_text is not None:
            previous, notes, excluded = project_schema(
                body.reference_text,
                body.reference_component or body.component,
                body.direction,
            )
            unknown.extend(
                {**n, "reason": "Исходная схема. " + n["reason"]} for n in notes
            )
            blocked.extend(excluded)
            old = [
                {**row, "external_id": "original:" + row["path"]} for row in previous
            ]
        ids = {row["path"]: row["external_id"] for row in old}
        for item in fields:
            item["external_id"] = ids.get(item["path"], None)
        reserved = set(ids.values())
        additions = [item["path"] for item in fields if item["external_id"] is None]
        for item in fields:
            if item["external_id"] is None:
                item["external_id"] = "new:" + item["path"]
                while item["external_id"] in reserved:
                    item["external_id"] = "new:" + item["external_id"]
                reserved.add(item["external_id"])
        hidden = set(blocked)

        def uncertain(path):
            return (
                "" in hidden
                or any(path[:i] in hidden for i, ch in enumerate(path) if ch in ".[")
                or path in hidden
            )

        risks = assess(old, fields, body.direction)
        return {
            "complete": not blocked,
            "unknown": unknown,
            "unknown_count": len(blocked),
            "direction": body.direction,
            "basis": "file" if body.reference_text is not None else "registry",
            "revision": rev["rev"],
            "incoming": len(fields),
            "added": additions,
            "risks": [
                r
                for r in risks
                if not (
                    uncertain(r["path"])
                    and r["reasons"][0]["code"] in ("removed", "required_added")
                )
            ],
        }
