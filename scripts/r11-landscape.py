"""Generate fixed-seed synthetic source files and separate evaluation truth."""

import argparse
import csv
import hashlib
import io
import json
import random
from collections import Counter
from pathlib import Path
from uuid import UUID

SEED = 811034
OBSERVED = "2026-03-16T00:00:00Z"


def csv_bytes(rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def batches(rows, max_rows=400, max_bytes=900000):
    batch = []
    size = 0
    for row in rows:
        # Count byte length, accounting conservatively for a header on every row.
        length = len(csv_bytes([row]))
        if length > max_bytes:
            raise ValueError("A single CSV row cannot fit")
        if batch and (len(batch) == max_rows or size + length > max_bytes):
            yield batch
            batch = []
            size = 0
        batch.append(row)
        size += length
    if batch:
        yield batch


def generate():
    rng = random.Random(SEED)
    keys = [f"REG-{i:03d}" for i in range(150)]
    systems = [
        {
            "external_id": key,
            "name": f"Реестр {i // 2:03d} / {i % 2 + 1}",
            "domain": f"Контур {i % 8}",
            "purpose": f"Функция {i % 21}",
            "owner_group": f"TEAM-{i % 100:03d}",
        }
        for i, key in enumerate(keys)
    ]
    people = [
        {
            "objectGUID": str(UUID(int=rng.getrandbits(128), version=4)),
            "account": f"lab-user-{j:03d}",
            "enabled": True,
        }
        for j in range(100)
    ]
    groups = [
        {
            "objectGUID": str(UUID(int=rng.getrandbits(128), version=4)),
            "team": f"TEAM-{j:03d}",
            "members": [p["objectGUID"]],
            "lead": p["objectGUID"],
        }
        for j, p in enumerate(people)
    ]
    flows, fields = [], []
    for i in range(1500):
        source, target = rng.sample(keys, 2)
        key = f"REG-F{i:04d}"
        flows.append(
            {
                "external_id": key,
                "interaction_id": f"REG-I{i:04d}",
                "interaction_name": f"Маршрут {i:04d}",
                "local_code": f"R{i}",
                "sender": source,
                "receiver": target,
                "role": "event",
                "reply_to": "",
                "format": "JSON",
                "label": f"Обмен {i:04d}",
                "environment": ["PROD", "TEST", "DEV"][i % 3],
                "transport": "HTTP",
                "owner_group": systems[keys.index(source)]["owner_group"],
            }
        )
        fields.extend(
            {
                "external_id": f"{key}-P{j:02d}",
                "flow_id": key,
                "contract_version": "1",
                "path": f"value{j:02d}",
                "type": "String" if j % 2 else "Integer",
                "required": "true",
                "nullable": "false",
                "master_id": source,
            }
            for j in range(10)
        )
    duplicates = [dict(systems[i], external_id=f"LEGACY-{i:03d}") for i in range(30)]
    conflicts = [
        dict(systems[i], owner_group=f"TEAM-{(i + 17) % 100:03d}") for i in range(20)
    ]
    prod = [f for f in flows if f["environment"] == "PROD"]
    stale = prod[:100]
    unmatched = prod[100:120]
    route = lambda f: {
        "flow": f["external_id"],
        "version": "1",
        "sender": f["sender"],
        "receiver": f["receiver"],
        "path": "/lab/" + f["local_code"],
        "method": "GET",
    }
    bundles = {
        "directory": {
            "source": "r11-directory",
            "environment": "PROD",
            "observed_at": OBSERVED,
            "complete": True,
            "users": people,
            "groups": groups,
        },
        "routes": {
            "source": "r11-esb",
            "environment": "PROD",
            "observed_at": OBSERVED,
            "complete": True,
            "routes": [route(f) for f in prod[120:300]]
            + [dict(route(f), receiver="UNKNOWN") for f in unmatched],
        },
        "routes-stale": {
            "source": "r11-archived-esb",
            "environment": "PROD",
            "observed_at": "2024-01-02T00:00:00Z",
            "complete": True,
            "routes": [route(f) for f in stale],
        },
        "openapi": {
            "openapi": "3.1.0",
            "info": {"title": "Synthetic", "version": "1"},
            "paths": {
                "/lab/" + f["local_code"]: {
                    "get": {
                        "operationId": f["external_id"],
                        "x-sender": f["sender"],
                        "x-receiver": f["receiver"],
                        "responses": {"200": {"description": "OK"}},
                    }
                }
                for f in prod[300:400]
            },
        },
        "prometheus": {
            "status": "success",
            "data": {
                "resultType": "vector",
                "result": [
                    {
                        "metric": {
                            "__name__": "ezarch_calls_5m",
                            "sender": f["sender"],
                            "receiver": f["receiver"],
                            "environment": "PROD",
                            "status": "ok",
                        },
                        "value": [1773619200, str(rng.randint(1, 150))],
                    }
                    for f in prod[400:]
                ],
            },
        },
        "1c": {
            "ВерсияФормата": "1.0",
            "Среда": "PROD",
            "ПолнаяВыгрузка": True,
            "ДатаВыгрузки": "2026-03-15T00:00:00Z",
            "ИнформационныеБазы": [
                {
                    "КодИС": row["external_id"],
                    "Наименование": row["name"],
                    "Владелец": row["owner_group"],
                    "Домен": row["domain"],
                    "Назначение": row["purpose"],
                    "Версия": "1",
                }
                for row in conflicts
            ],
            "РегламентныеОбмены": [],
        },
    }
    truth = {
        "seed": SEED,
        "systems": systems,
        "flows": flows,
        "fields": fields,
        "duplicates": {
            x["external_id"]: systems[i]["external_id"]
            for i, x in enumerate(duplicates)
        },
        "conflicts": [s["external_id"] for s in conflicts],
        "stale": [f["external_id"] for f in stale],
        "unknown": [f["external_id"] for f in unmatched],
    }
    return (
        {"systems": systems, "flows": flows, "fields": fields},
        duplicates,
        bundles,
        truth,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    master, duplicates, sources, truth = generate()
    input_dir = args.output / "inputs"
    input_dir.mkdir()
    manifest = []
    for kind, rows in master.items():
        for i, block in enumerate(batches(rows)):
            data = csv_bytes(block)
            file = f"{kind}-{i:03d}.csv"
            (input_dir / file).write_bytes(data)
            manifest.append(
                {
                    "file": file,
                    "kind": kind,
                    "rows": len(block),
                    "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
            )
    (input_dir / "duplicates.csv").write_bytes(csv_bytes(duplicates))
    for name, body in sources.items():
        (input_dir / (name + ".json")).write_text(json.dumps(body, ensure_ascii=False))
    (args.output / "truth.json").write_text(json.dumps(truth, ensure_ascii=False))
    (input_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(
        json.dumps(
            {
                "seed": SEED,
                "chunks": len(manifest),
                "rows": Counter({k: len(v) for k, v in master.items()}),
                "duplicates": len(duplicates),
                "conflicts": len(truth["conflicts"]),
                "stale": len(truth["stale"]),
            }
        )
    )


if __name__ == "__main__":
    main()
