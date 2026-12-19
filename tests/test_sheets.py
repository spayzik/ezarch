import base64
import csv
import io
from pathlib import Path

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook

from apps.api.core import columns, parse
from apps.api.sheets import template


def test_equivalent():
    book = load_workbook(io.BytesIO(template(columns)))
    files = {}
    for name in columns:
        text = Path("fixtures", name + ".csv").read_text(encoding="utf-8-sig")
        files[name + ".csv"] = text
        for row in csv.DictReader(io.StringIO(text)):
            book[name].append([row[key] for key in columns[name].split()])

    def read():
        buf = io.BytesIO()
        book.save(buf)
        return parse({"demo.xlsx": base64.b64encode(buf.getvalue()).decode()})

    assert parse(files) == read()
    book["systems"]["A2"] = "=1+1"
    with pytest.raises(HTTPException):
        read()
    book["systems"]["A2"] = "CRM"
    book["systems"]["A2"].hyperlink = "https://invalid.example"
    with pytest.raises(HTTPException):
        read()


def test_columns():
    text = Path("fixtures/systems.csv").read_text().replace("external_id", "Код")
    rows = parse({"systems.csv": text}, profile={"systems": {"external_id": "Код"}})
    assert rows[0][1]["external_id"] == "CRM"
    assert "plan_rub_2026" not in rows[0][1]
