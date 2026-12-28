import csv
import io
import json
from collections import Counter, defaultdict, deque
from hashlib import sha256

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .core import Jsonb, columns, event, require, roles, who
from .identity import lock_current_role
from .sheets import spreadsheet


class Settings(BaseModel):
    namespace: str = Field(default="demo-register", pattern=r"^[a-zA-Z0-9._-]{1,80}$")
    profile: dict[str, dict[str, str]] = Field(default_factory=dict)
    delimiter: str = ","
    sheets: dict[str, str] = Field(default_factory=dict, max_length=64)


class Files(Settings):
    files: dict[str, str] = Field(max_length=32)
    owners: dict[str, str] = Field(default_factory=dict, max_length=5000)


class Rebase(BaseModel):
    expected_base: int = Field(ge=0)
    selected: list[int] = Field(max_length=5000)


def digest(data):
    return sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def require_file_size(files):
    try:
        size = sum(len(raw.encode("utf-8")) for raw in files.values())
    except UnicodeEncodeError:
        require(False, "Проверьте кодировку файла", 422)
        return
    require(size <= 1000000, "Слишком большой файл", 413)


def tables(files, delimiter):
    require(delimiter in (",", ";", "\t"), "Неизвестный разделитель", 422)
    require_file_size(files)
    for path, raw in sorted(files.items()):
        require(
            0 < len(path) <= 230
            and not any(x in path for x in ("/", "\\", "\x00"))
            and "\x00" not in raw,
            "Проверьте имя файла и кодировку",
            422,
        )
        try:
            if path.lower().endswith(".xlsx"):
                for name, value in spreadsheet(raw, None, delimiter):
                    title = name.removesuffix(".csv")
                    yield path + " / " + title, title, value
            else:
                yield path, path[:-4] if path.lower().endswith(".csv") else path, raw
        except HTTPException as error:
            raise HTTPException(
                error.status_code, f"{path} · {error.detail}"
            ) from error


def sensitive(name):
    return (
        name.strip()
        .casefold()
        .startswith(
            (
                "plan_rub",
                "actual_rub",
                "cost_",
                "price_rub",
                "authorization",
                "password",
                "secret",
                "token",
                "payload",
            )
        )
    )


def extract(
    files,
    delimiter=",",
    profile=None,
    namespace="demo-register",
    sheets=None,
    owners=None,
):
    result = []
    ignored = set()
    seen = set()
    for path, default, value in tables(files, delimiter):
        kind = (sheets or {}).get(path, default)
        if kind == "ignore":
            continue
        require(
            kind in columns and kind not in seen,
            f"{path} · строка 1 · Сопоставьте лист с одной свободной таблицей",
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
            len(set(headers)) == len(headers)
            and len(set(filter(None, names))) == sum(bool(h) for h in names),
            f"{path} · строка 1 · Повтор заголовка или сопоставления",
            422,
        )
        protected = {x for x in headers if sensitive(x)}
        ignored.update(set(headers) - set(names) | protected)
        for raw_row in reader:
            require(len(result) < 5000, "Не более 5000 строк", 422)
            data = {
                key: (raw_row.get(h) or "").strip() if h and h not in protected else ""
                for key, h in zip(keys, names)
            }
            if not data.get("owner_group") and kind in ("systems", "flows"):
                owner = (owners or {}).get(kind + ":" + data["external_id"], "").strip()
                require(
                    len(owner) <= 128 and "\x00" not in owner,
                    "Проверьте длину команды",
                    422,
                )
                if owner:
                    data["owner_group"] = owner
            missing = [k for k in keys if k != "reply_to" and not data[k]]
            error = "Нет значения · " + ", ".join(missing) if missing else ""
            if None in raw_row:
                error = "Лишние значения в строке"
            if not data["external_id"]:
                error = (
                    "Нет внешнего ID. Согласуйте устойчивый ключ и сопоставьте колонку."
                )
            if (
                kind == "fields"
                and not missing
                and any(
                    data[k] not in ("true", "false") for k in ("required", "nullable")
                )
            ):
                error = "Для required и nullable укажите true или false"
            if (
                kind == "flows"
                and not missing
                and data["role"] not in ("request", "response", "event", "ack", "error")
            ):
                error = "Неизвестная роль потока"
            result.append(
                {
                    "kind": kind,
                    "data": data,
                    "file": path,
                    "line": reader.line_num,
                    "error": error,
                    "checksum": digest(data),
                }
            )
    require(seen or not files, "Выберите лист для загрузки", 422)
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
    names = defaultdict(set)
    for r in candidates:
        if r["kind"] == "systems" and r["data"].get("name"):
            names[r["data"]["name"].strip().lower()].add(r["data"]["external_id"])
    if names:
        # LC_CTYPE=C leaves Cyrillic uppercase while Python lower() does not.
        # Apply the same Unicode case mapping even on minimal Local clusters.
        for record in c.execute(
            """select id, lower(trim(data->>'name') collate catalog_numeric) label
               from systems
               where lower(trim(data->>'name') collate catalog_numeric)=any(%s)""",
            (list(names),),
        ):
            names[record["label"]].add(record["id"])
    duplicates = [
        {"name": name, "ids": sorted(ids)}
        for name, ids in names.items()
        if len(ids) > 1
    ]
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
        if old and r["previous"] and not r["replayed"]:
            # An import cannot silently take ownership of manual changes since
            # its last publication. Other sources need a separate decision.
            if link and digest({k: old.get(k, "") for k in d}) != link["checksum"]:
                r["error"] = (
                    "Опубликованы ручные правки. Сравните с карточкой и оформите отдельный проект."
                )
            elif not link:
                r["error"] = (
                    "Запись создана вручную. Сравните с карточкой и оформите отдельный проект."
                )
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
        "duplicates": duplicates,
        "unassigned": [
            {
                "kind": r["kind"],
                "id": r["data"]["external_id"],
                "file": r["file"],
                "line": r["line"],
            }
            for r in candidates
            if r["kind"] in ("systems", "flows")
            and not r["data"]["owner_group"]
            and r["data"]["external_id"]
        ],
        "preview_flows": [
            {
                key: r["data"][key]
                for key in (
                    "external_id",
                    "environment",
                    "local_code",
                    "sender",
                    "receiver",
                    "owner_group",
                )
            }
            for r in candidates
            if r["kind"] == "flows" and not r["error"]
        ],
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
    @api.post("/imports/layout")
    def layout(body: Files, examples: bool = False, user=User):
        require(user == "analyst")
        output = []
        for path, default, value in tables(body.files, body.delimiter):
            try:
                reader = csv.reader(
                    io.StringIO(value.lstrip("\ufeff")),
                    delimiter=body.delimiter,
                    strict=True,
                )
                headers = next(reader, [])
                example = next(reader, []) if examples else []
            except csv.Error as e:
                raise HTTPException(
                    422, f"{path} · строка 1 · Проверьте разделитель и заголовки"
                ) from e
            require(
                0 < len(headers) <= 64
                and all(len(h) <= 255 and "\x00" not in h for h in headers),
                f"{path} · строка 1 · Нужно от 1 до 64 заголовков",
                422,
            )
            samples = {
                name: cell[:80]
                for name, cell in zip(headers, example, strict=False)
                if not sensitive(name)
            }
            output.append(
                {
                    **({"samples": samples} if examples else {}),
                    "sheet": path,
                    "kind": default if default in columns else "",
                    "headers": [h for h in headers if not sensitive(h)],
                }
            )
        return output

    @api.put("/imports/{id}/selection")
    def selection(id: int, selected: list[int], user=User, c=DB):
        require(user == "analyst")
        row = c.execute(
            "select result from jobs where id=%s and actor=%s and kind='import' and status='done' for update",
            (id, who(user)),
        ).fetchone()
        require(row, "Загрузка недоступна", 404)
        require(
            len(selected) == len(set(selected))
            and all(0 <= i < len(row["result"]["items"]) for i in selected),
            "Проверьте строки",
            422,
        )
        c.execute(
            "update jobs set result=jsonb_set(result,'{selection}',%s) where id=%s",
            (Jsonb(selected), id),
        )
        return {"saved": len(selected)}

    @api.post("/imports/{id}/rebase")
    def rebase(id: int, data: Rebase, user=User, c=DB):
        require(user == "analyst")
        lock_current_role(c, user)
        require(
            c.execute("select 1 from org for share").fetchone(),
            "Организация не настроена",
            409,
        )
        row = c.execute(
            "select result from jobs where id=%s and actor=%s and kind='import' and status='done' for update",
            (id, who(user)),
        ).fetchone()
        require(row, "Загрузка недоступна", 404)
        saved = row["result"]
        require(
            saved.get("base") == data.expected_base,
            "Предпросмотр уже изменён. Откройте его заново.",
            409,
        )
        require(
            not c.execute(
                "select 1 from applied where actor=%s and body->0=to_jsonb(%s::bigint)",
                (who(user), id),
            ).fetchone(),
            "Для этой загрузки уже создан проект",
            409,
        )
        items = saved.get("items", [])
        proof = saved.get("evidence", [])
        selection = set(data.selected)
        require(
            items
            and len(items) == len(proof)
            and saved.get("namespace")
            and len(selection) == len(data.selected)
            and all(0 <= i < len(items) for i in selection),
            "Нужны строки предпросмотра с основаниями и корректный выбор",
            422,
        )
        records = [
            {
                "kind": kind,
                "data": record,
                "file": value["file"],
                "line": value["line"],
                "checksum": value["checksum"],
                "error": "",
            }
            for (kind, record), value in zip(items, proof, strict=True)
        ]
        refreshed = preview(
            c,
            {
                "rows": records,
                "namespace": saved["namespace"],
                "ignored": saved["ignored"],
            },
        )
        selected_ids = {(items[i][0], items[i][1]["external_id"]) for i in selection}
        old_dupes = {
            key for group in saved.get("duplicates", []) for key in group["ids"]
        }
        new_dupes = {
            key for group in refreshed.get("duplicates", []) for key in group["ids"]
        } - old_dupes
        refreshed["selection"] = [
            i
            for i, (kind, value) in enumerate(refreshed["items"])
            if (kind, value["external_id"]) in selected_ids
            and not (kind == "systems" and value["external_id"] in new_dupes)
        ]
        refreshed["errors"] = [
            *saved.get("errors", []),
            *refreshed["errors"],
        ]
        c.execute("update jobs set result=%s where id=%s", (Jsonb(refreshed), id))
        event(c, user, "import_rebase", {"job": id, "base": refreshed["base"]})
        return {"base": refreshed["base"], "retained": len(refreshed["selection"])}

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
