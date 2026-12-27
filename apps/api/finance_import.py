"""One annual baseline per system, period and kind. Never import through catalog jobs."""

import csv
import io
import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from .core import event, require
from .discovery import digest
from .expenses import baseline_detail
from .initiatives import global_finance


class LedgerFile(BaseModel):
    period: int = Field(ge=2000, le=2100)
    kind: Literal["plan", "actual"]
    filename: str = Field(min_length=1, max_length=128)
    content: str = Field(min_length=1, max_length=1000000)
    delimiter: Literal[",", ";"] = ","
    expected: str | None = None


def parse_ledger(data):
    reader = csv.DictReader(
        io.StringIO(data.content.lstrip("\ufeff")),
        delimiter=data.delimiter,
        strict=True,
    )
    column = f"{data.kind}_rub_{data.period}"
    headers = reader.fieldnames or []
    require(
        len(headers) == len(set(headers)) and {"external_id", column} <= set(headers),
        "Нужны уникальные колонки external_id и " + column,
        422,
    )
    records = {}
    for row in reader:
        key = (row.get("external_id") or "").strip()
        amount = (row.get(column) or "").strip()
        require(
            key
            and key not in records
            and None not in row
            and re.fullmatch(r"[0-9]{1,16}([.][0-9]{1,2})?", amount),
            f"Проверьте код и сумму в строке {reader.line_num}",
            422,
        )
        records[key] = Decimal(amount).quantize(Decimal("0.01"))
        require(len(records) <= 5000, "Не более 5000 строк", 422)
    require(records, "Нет строк", 422)
    return records


def reconcile(c, data):
    try:
        records = parse_ledger(data)
    except csv.Error:
        require(False, "Некорректный CSV", 422)
    if data.expected:
        c.execute("lock table costs in share row exclusive mode")
    known = {
        r["id"]: r["amount"]
        for r in c.execute(
            """select s.id,c.amount from systems s left join costs c
        on c.system=s.id and c.period=%s and c.kind=%s where s.id=any(%s)""",
            (data.period, data.kind, list(records)),
        )
    }
    require(
        len(known) == len(records), "Сначала опубликуйте все указанные системы", 422
    )
    require(
        not c.execute(
            """select 1 from allocations a join expenses e using(period,kind,reference)
                       where period=%s and kind=%s and lower(reference)=lower(%s) and system=any(%s) and not included""",
            (data.period, data.kind, data.filename, list(records)),
        ).fetchone(),
        "Источник учтён отдельной статьёй. Сверьте детализацию",
        409,
    )
    used = baseline_detail(c, data.period, data.kind, records)
    require(
        all(records[k] >= v for k, v in used.items()),
        "Годовая сумма меньше уже учтённой детализации",
        422,
    )
    diff = [
        {
            "system": k,
            "before": str(known[k]) if known[k] is not None else None,
            "after": str(v),
        }
        for k, v in sorted(records.items())
        if known[k] != v
    ]
    checksum = digest(
        [
            data.period,
            data.kind,
            data.filename,
            {k: str(v) for k, v in records.items()},
            diff,
        ]
    )
    if data.expected and diff:
        require(
            data.expected == checksum, "Суммы изменились. Сверьте файл повторно", 409
        )
        c.executemany(
            """insert into costs(system,period,kind,amount,source) values(%s,%s,%s,%s,%s)
           on conflict(system,period,kind) do update set amount=excluded.amount,source=excluded.source""",
            [
                (
                    k["system"],
                    data.period,
                    data.kind,
                    Decimal(k["after"]),
                    data.filename,
                )
                for k in diff
            ],
        )
    return {
        "changes": diff,
        "checksum": checksum,
        "sum": str(sum(records.values())),
        "rows": len(records),
    }


def register(api, User, DB):
    @api.post("/costs/import")
    def upload(data: LedgerFile, user=User, c=DB):
        global_finance(c, user, write=bool(data.expected))
        result = reconcile(c, data)
        if data.expected and result["changes"]:
            event(
                c,
                user,
                "baseline_import",
                {
                    "period": data.period,
                    "kind": data.kind,
                    "count": len(result["changes"]),
                    "checksum": result["checksum"],
                },
            )
        return result


def preview_actual(c, name, doc):
    """Project only allowed columns. A feed cannot supply an approval checksum."""
    data = LedgerFile(
        period=doc["period"],
        filename=name + ".csv",
        content=doc["content"],
        delimiter=doc.get("delimiter", ","),
        kind="actual",
    )
    records = parse_ledger(data)
    require(
        Decimal(str(doc["total"])) == sum(records.values()),
        "Не совпала контрольная сумма факта",
        422,
    )
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["external_id", f"actual_rub_{data.period}"])
    writer.writerows(records.items())
    data.delimiter = ","
    data.content = out.getvalue()
    return {"input": data.model_dump(), "preview": reconcile(c, data)}
