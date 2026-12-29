import json

import pytest
from fastapi import HTTPException

from apps.api.compatibility import assess
from apps.api.schema_walk import project_schema


def test_local_recursion_and_shared_schemas_are_distinguished():
    part = {
        "type": "object",
        "properties": {
            "next": {"$ref": "#/$defs/node"},
            "price": {"type": ["number", "null"]},
        },
    }
    root = {
        "$defs": {"node": part},
        "properties": {
            "rows": {"type": "array", "items": {"$ref": "#/$defs/node"}},
            "first": {"$ref": "#/$defs/node"},
            "ambiguous": {"anyOf": [{}, {}]},
        },
    }
    fields, unknown, blocked = project_schema(json.dumps(root))
    assert {f["path"] for f in fields if f["nullable"]} == {
        "rows[].price",
        "first.price",
    }
    assert set(blocked) == {"rows[].next", "first.next", "ambiguous"}
    assert len(unknown) == 3
    with pytest.raises(HTTPException) as err:
        project_schema('{"properties":{"path":{"$ref":"https://example.invalid"}}}')
    assert err.value.status_code == 422


def test_direction_null_and_enum():
    old = [
        dict(external_id="p", path="amount", required=True, nullable=False, enum=["A"])
    ]
    new = [dict(old[0], required=False, nullable=True, enum=["A", "B"])]
    assert not assess(old, new, "request")
    assert {r["code"] for r in assess(old, new, "response")[0]["reasons"]} == {
        "optional",
        "null_added",
        "enum_response",
    }
    assert {r["code"] for r in assess(new, old, "request")[0]["reasons"]} == {
        "required",
        "nullable",
        "enum_request",
    }


def test_unknown_does_not_claim_compatibility_and_limits_expansion():
    root = {"type": "string"}
    for i in range(40):
        root = {"type": "array", "items": root}
    assert project_schema(json.dumps(root))[2]
    with pytest.raises(HTTPException):
        project_schema(
            json.dumps(
                {"properties": {str(i): {"type": "number"} for i in range(5001)}}
            )
        )


def test_conservative_includes_response_breakage_and_ref_visibility():
    before = [
        {"external_id": "p", "path": "amount", "required": True, "nullable": False}
    ]
    after = [dict(before[0], required=False, nullable=True)]
    assert {e["code"] for e in assess(before, after)[0]["reasons"]} == {
        "optional",
        "null_added",
    }
    for mode, annotation in [("request", "readOnly"), ("response", "writeOnly")]:
        root = {
            "$defs": {"x": {"type": "number"}},
            "properties": {
                "skip": {"$ref": "#/$defs/x", annotation: True},
                "keep": {"type": "string"},
            },
        }
        assert [
            f["path"] for f in project_schema(json.dumps(root), direction=mode)[0]
        ] == ["keep"]
