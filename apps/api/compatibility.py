"""Conservative compatibility assessment from two approved field snapshots."""

from fastapi import Query

from .core import require, roles

RULES = {
    "removed": "Удалено поле из опубликованного контракта",
    "required_added": "Добавлено обязательное поле",
    "required": "Поле стало обязательным",
    "nullable": "Поле перестало допускать null",
    "type": "Изменился объявленный тип",
    "path": "Изменился путь поля",
}


def flag(value):
    return value is True or value == "true"


def assess(old_fields, new_fields):
    old = {field["external_id"]: field for field in old_fields}
    new = {field["external_id"]: field for field in new_fields}
    assessed = []
    for identity in sorted(old.keys() | new.keys()):
        before, after = old.get(identity), new.get(identity)
        reasons = []
        if after is None:
            reasons.append("removed")
        elif before is None:
            if flag(after.get("required")):
                reasons.append("required_added")
        else:
            if flag(after.get("required")) and not flag(before.get("required")):
                reasons.append("required")
            if flag(before.get("nullable")) and not flag(after.get("nullable")):
                reasons.append("nullable")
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
        require(older < newer, "Укажите более раннюю ревизию для сравнения", 422)
        table = "scoped_contracts" if user == "auditor" else "contract_versions"
        snapshots = {
            row["revision"]: row["fields"]
            for row in c.execute(
                f"select revision,fields from {table} where flow=%s and revision=any(%s)",
                (flow, [older, newer]),
            )
        }
        require(len(snapshots) == 2, "Обе ревизии должны быть доступны", 404)
        return {
            "flow": flow,
            "older": older,
            "newer": newer,
            "potential_breaks": assess(snapshots[older], snapshots[newer]),
        }
