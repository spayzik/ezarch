import csv
import io
import json
from collections import Counter, defaultdict, deque
from hashlib import sha256

from pydantic import BaseModel, Field

from .core import Jsonb, columns, require, roles, who
from .sheets import spreadsheet


class Settings(BaseModel):
    namespace: str = Field(default="demo-register", pattern=r"^[a-zA-Z0-9._-]{1,80}$")
    profile: dict[str, dict[str, str]] = Field(default_factory=dict)
    delimiter: str = ","


class Files(Settings):
    files: dict[str, str]


def digest(data):
    return sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def extract(files, delimiter=",", profile=None, namespace="demo-register"):
    require(delimiter in (",", ";", "\t"), "Неизвестный разделитель", 422)
    result = []
    ignored = set()
    seen = set()
    for path, raw in sorted(files.items()):
        for name, value in (
            spreadsheet(raw, columns, delimiter)
            if path.lower().endswith(".xlsx")
            else [(path, raw)]
        ):
            kind = name.removesuffix(".csv")
            require(
                kind in columns and kind not in seen,
                "Проверьте имя файла и повторяющиеся таблицы",
                422,
            )
            seen.add(kind)
            reader = csv.DictReader(
                io.StringIO(value.lstrip("\ufeff")), delimiter=delimiter, strict=True
            )
            keys = columns[kind].split()
            aliases = (profile or {}).get(kind, {})
            names = [aliases.get(key, key) for key in keys]
            headers = reader.fieldnames or []
            require(
                len(set(headers)) == len(headers) and len(set(names)) == len(names),
                "Повтор заголовка или сопоставления",
                422,
            )
            protected = {
                x
                for x in headers
                if x.lower().startswith(
                    ("plan_rub", "actual_rub", "cost_", "price_rub")
                )
            }
            ignored.update(set(headers) - set(names) | protected)
            for raw_row in reader:
                require(len(result) < 5000, "Не более 5000 строк", 422)
                data = {
                    key: (raw_row.get(h) or "").strip() if h not in protected else ""
                    for key, h in zip(keys, names)
                }
                missing = [k for k in keys if k != "reply_to" and not data[k]]
                error = "Нет значения · " + ", ".join(missing) if missing else ""
                if None in raw_row:
                    error = "Лишние значения в строке"
                if not data["external_id"]:
                    error = "Нет внешнего ID. Согласуйте устойчивый ключ и сопоставьте колонку."
                if (
                    kind == "fields"
                    and not missing
                    and any(
                        data[k] not in ("true", "false")
                        for k in ("required", "nullable")
                    )
                ):
                    error = "Для required и nullable укажите true или false"
                if (
                    kind == "flows"
                    and not missing
                    and data["role"]
                    not in ("request", "response", "event", "ack", "error")
                ):
                    error = "Неизвестная роль потока"
                result.append(
                    {
                        "kind": kind,
                        "data": data,
                        "file": path if path == name else path + " / " + kind,
                        "line": reader.line_num,
                        "error": error,
                        "checksum": digest(data),
                    }
                )
    result.sort(key=lambda row: tuple(columns).index(row["kind"]))
    counts = Counter((r["kind"], r["data"]["external_id"]) for r in result)
    for r in result:
        if not r["error"] and counts[r["kind"], r["data"]["external_id"]] > 1:
            r["error"] = "Повтор внешнего ID"
    return {"namespace": namespace, "rows": result, "ignored": sorted(ignored)}


def preview(c, parsed):
    org = c.execute("select rev from org for share").fetchone()
    require(org, "Организация не настроена", 409)
    candidates = parsed["rows"]
    source = parsed["namespace"]
    deps = {
        "sender": "systems",
        "receiver": "systems",
        "master_id": "systems",
        "flow_id": "flows",
        "reply_to": "flows",
        "source_field": "fields",
        "target_field": "fields",
    }
    needed = {k: set() for k in columns}
    for r in candidates:
        d = r["data"]
        needed[r["kind"]].add(d["external_id"])
        for attr, k in deps.items():
            if d.get(attr):
                needed[k].add(d[attr])
    existing = {}
    bindings = {}
    for k, ids in needed.items():
        if ids:
            existing.update(
                {
                    (k, x["id"]): x["data"]
                    for x in c.execute(
                        f"select id,data from {k} where id=any(%s)", (list(ids),)
                    )
                }
            )
            bindings.update(
                {
                    (k, x["external_id"]): x
                    for x in c.execute(
                        "select * from source_bindings where kind=%s and external_id=any(%s)",
                        (k, list(ids)),
                    )
                }
            )
    for r in candidates:
        d = r["data"]
        key = r["kind"], d["external_id"]
        old = existing.get(key)
        link = bindings.get(key)
        if link and link["namespace"] != source:
            r["error"] = "Код уже закреплён за другим источником"
        r["previous"] = (
            {k: old.get(k) for k, v in d.items() if old.get(k) != v} if old else None
        )
        r["replayed"] = bool(link and link["checksum"] == r["checksum"])
    for r in candidates:
        d = r["data"]
        if r["kind"] == "flows" and not r["error"]:
            if (
                any(
                    existing.get(("systems", d[x]), {}).get("lifecycle") == "archived"
                    for x in ("sender", "receiver")
                )
                and ("flows", d["external_id"]) not in existing
            ):
                r["error"] = "Архивная сторона обмена"
            if d["role"] == "response" and not d.get("reply_to"):
                r["error"] = "Не указан исходный запрос"
    available = {
        (x["kind"], x["data"]["external_id"]) for x in candidates if not x["error"]
    }
    dependents = defaultdict(list)
    missing = deque()
    for r in candidates:
        if r["error"]:
            continue
        for attr, k in deps.items():
            value = r["data"].get(attr)
            key = k, value
            if value and key not in existing:
                dependents[key].append(r)
                if key not in available:
                    missing.append(key)
    while missing:
        key = missing.popleft()
        for row in dependents.pop(key, []):
            if not row["error"]:
                row["error"] = f"Нет зависимости {key[1]}"
                missing.append((row["kind"], row["data"]["external_id"]))
    valid = [
        r
        for r in candidates
        if not r["error"] and not r["replayed"] and r["previous"] != {}
    ]
    return {
        "base": org["rev"],
        "namespace": source,
        "ignored": parsed["ignored"],
        "items": [[r["kind"], r["data"]] for r in valid],
        "evidence": [
            {k: r[k] for k in ("file", "line", "checksum", "previous")} for r in valid
        ],
        "errors": [
            {"file": r["file"], "line": r["line"], "message": r["error"]}
            for r in candidates
            if r["error"]
        ],
    }


def attach(c, change, source, items, evidence, job=None):
    if not items:
        return
    c.executemany(
        """insert into import_evidence(change_id,namespace,kind,external_id,file_name,line,checksum,previous,job)
         values(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        [
            (
                change,
                source,
                k,
                d["external_id"],
                e["file"],
                e["line"],
                e["checksum"],
                Jsonb(e["previous"]),
                job,
            )
            for (k, d), e in zip(items, evidence, strict=True)
        ],
    )


def publish(c, change, revision):
    c.execute(
        """insert into source_bindings(namespace,kind,external_id,checksum,revision)
        select namespace,kind,external_id,checksum,%s from import_evidence where change_id=%s
        on conflict(namespace,kind,external_id) do update set checksum=excluded.checksum,revision=excluded.revision""",
        (revision, change),
    )


def register(api, User, DB):
    @api.get("/import-profiles")
    def profiles(user=User, c=DB):
        require(user == "analyst")
        return c.execute(
            "select name,settings from import_profiles where actor=%s order by name",
            (who(user),),
        ).fetchall()

    @api.put("/import-profiles/{name}")
    def save(name: str, settings: Settings, user=User, c=DB):
        require(user == "analyst")
        require(
            0 < len(name.strip()) <= 60 and settings.delimiter in (",", ";", "\t"),
            "Проверьте настройки",
            422,
        )
        c.execute(
            """insert into import_profiles(actor,name,settings) values(%s,%s,%s)
          on conflict(actor,name) do update set settings=excluded.settings,updated=now()""",
            (who(user), name.strip(), Jsonb(settings.model_dump())),
        )
        return True

    @api.get("/changes/{id}/evidence")
    def evidence(id: int, user=User, c=DB):
        require(user in roles[1:5])
        return c.execute(
            "select * from import_evidence where change_id=%s order by file_name,line",
            (id,),
        ).fetchall()
