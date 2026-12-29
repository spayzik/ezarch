"""Conservative compatibility assessment from two approved field snapshots."""

import json

from fastapi import Query

from .core import require, roles

RULES = {
    "optional": "Обязательное поле ответа стало необязательным",
    "null_added": "В ответе теперь возможен null",
    "enum_request": "Список допустимых значений запроса сужен",
    "enum_response": "В ответе возможны новые значения",
    "removed": "Удалено поле из опубликованного контракта",
    "required_added": "Добавлено обязательное поле",
    "required": "Поле стало обязательным",
    "nullable": "Поле перестало допускать null",
    "type": "Изменился объявленный тип",
    "path": "Изменился путь поля",
}


def flag(value):
    return value is True or value == "true"


def assess(old_fields, new_fields, direction="conservative"):
    old = {field["external_id"]: field for field in old_fields}
    new = {field["external_id"]: field for field in new_fields}
    assessed = []
    for identity in sorted(old.keys() | new.keys()):
        before, after = old.get(identity), new.get(identity)
        reasons = []
        if after is None:
            reasons.append("removed")
        elif before is None:
            if direction != "response" and flag(after.get("required")):
                reasons.append("required_added")
        else:
            if (
                direction != "response"
                and flag(after.get("required"))
                and not flag(before.get("required"))
            ):
                reasons.append("required")
            if (
                direction != "response"
                and flag(before.get("nullable"))
                and not flag(after.get("nullable"))
            ):
                reasons.append("nullable")
            if direction == "response":
                if flag(before.get("required")) and not flag(after.get("required")):
                    reasons.append("optional")
                if not flag(before.get("nullable")) and flag(after.get("nullable")):
                    reasons.append("null_added")
            prior, now = before.get("enum"), after.get("enum")

            def keys(values):
                return {json.dumps(item, sort_keys=True) for item in values or []}

            if (
                direction != "response"
                and now
                and (not prior or keys(prior) - keys(now))
            ):
                reasons.append("enum_request")
            if (
                direction != "request"
                and prior
                and (not now or keys(now) - keys(prior))
            ):
                reasons.append("enum_response")
            reasons.extend(
                key for key in ("type", "path") if before.get(key) != after.get(key)
            )
        if reasons:
            assessed.append(
                {
                    "field": identity,
                    "path": (after or before).get("path"),
                    "reasons": [{"code": key, "label": RULES[key]} for key in reasons],
                }
            )
    return assessed


def register(api, User, DB):
    @api.get("/contracts/compatibility")
    def compatibility(
        flow: str = Query(min_length=1, max_length=230),
        older: int = Query(ge=1),
        newer: int = Query(ge=1),
        user=User,
        c=DB,
    ):
        require(user in (*roles[1:5], "auditor"))
        require(older < newer, "Выберите более раннюю версию", 422)
        table = "scoped_contracts" if user == "auditor" else "contract_versions"
        snapshots = {
            row["revision"]: row["fields"]
            for row in c.execute(
                f"select revision,fields from {table} where flow=%s and revision=any(%s)",
                (flow, [older, newer]),
            )
        }
        require(len(snapshots) == 2, "Для сравнения нужен доступ к обеим версиям", 404)
        return {
            "flow": flow,
            "older": older,
            "newer": newer,
            "potential_breaks": assess(snapshots[older], snapshots[newer]),
        }
