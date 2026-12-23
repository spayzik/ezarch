import pytest
from fastapi import HTTPException
from test_core import post

from apps.api.imports import extract

HEADER = "external_id,name,domain,purpose,owner_group\n"


def test_import_checks_octets_before_enqueuing():
    value = HEADER + "Я" * 510000
    assert len(value) < 1000000 < len(value.encode())
    for path in ("imports", "imports/layout"):
        result = post(path, "analyst", {"files": {"systems.csv": value}})
        assert result.status_code == 413


def test_import_row_boundary_is_preserved():
    text = HEADER + "".join(f"A{i},A{i},Lab,Lab,T\n" for i in range(5000))
    assert len(extract({"systems.csv": text})["rows"]) == 5000
    with pytest.raises(HTTPException) as error:
        extract({"systems.csv": text + "Extra,Extra,Lab,Lab,T\n"})
    assert error.value.status_code == 422
