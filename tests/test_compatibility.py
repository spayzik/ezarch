from test_contracts import propose
from test_core import client, post, publish

from apps.api.compatibility import assess


def check(role="analyst", newer=2):
    return client.get(
        f"/api/v1/contracts/compatibility?flow=F-A4&older=1&newer={newer}",
        headers={"X-Demo": role},
    )


def test_compatibility_uses_published_versions_and_scope():
    post(
        "setup", data={"name": "Проверка", "domain": "Лаборатория", "demo": True}
    ).raise_for_status()
    assert check().status_code == 404
    assert publish(propose("discount")) == 200
    assert check("reader").status_code == 403
    assert check(newer=1).status_code == 422
    body = check().raise_for_status().json()
    assert body["flow"] == "F-A4"
    assert body["older"] == 1 and body["newer"] == 2


def test_compatibility_distinguishes_optional_additions_and_constraints():
    def row(id, **values):
        return {
            "external_id": id,
            "path": id,
            "required": "false",
            "nullable": "true",
            "type": "String",
            **values,
        }

    result = assess(
        [row("renamed"), row("removed")],
        [
            row("renamed", path="next", type="Integer", required=True, nullable=False),
            row("must", required="true"),
            row("optional"),
        ],
    )
    by_field = {item["field"]: {r["code"] for r in item["reasons"]} for item in result}
    assert by_field == {
        "renamed": {"type", "path", "required", "nullable"},
        "must": {"required_added"},
        "removed": {"removed"},
    }
