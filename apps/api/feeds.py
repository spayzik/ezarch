"""Operator-managed endpoints. Neither the UI nor a job can supply a URL."""

import base64
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from decimal import InvalidOperation
from typing import Literal
from urllib.parse import unquote, urlsplit

import httpx
from fastapi import HTTPException, Query
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from .core import Jsonb, event, require, tx, who
from .discovery import digest, owner_source, sync
from .feed_formats import FORMATS, PRIVATE, project
from .feed_transport import decode, read_http
from .initiatives import global_finance
from .jobs import enqueue


class Feed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    kind: Literal[
        "calls",
        "routes",
        "openapi",
        "directory",
        "survey",
        "actual",
        "kubernetes",
        "github",
        "gitlab",
        "kafka",
        "gateway",
        "otel",
        "prometheus",
        "1c",
        "excel",
        "1c-actual",
        "excel-actual",
        "jira",
        "confluence",
    ]
    mode: Literal["test-http", "test-ldap", "service"] | None = None
    revision: str = Field(default="", max_length=64)
    readers: list[str] = Field(default_factory=list, max_length=256)
    private_object_id: str | None = Field(default=None, pattern=r"^[0-9]{1,32}$")
    paused: bool = False
    environment: Literal["PROD", "TEST", "DEV"]
    url: str
    seconds: int = Field(default=3600, ge=30, le=604800)

    @model_validator(mode="after")
    def endpoint(self):
        if self.kind == "survey" and owner_source(self.name):
            raise ValueError("Reserved source name")
        u = urlsplit(self.url)
        ldap = self.kind == "directory" and u.scheme in ("ldaps", "ldap")
        loopback = u.hostname in ("127.0.0.1", "::1")
        if (
            not u.hostname
            or u.port == 0
            or u.username is not None
            or u.fragment
            or u.query
            or any(ch.isspace() or ch == "\\" for ch in self.url)
        ):
            raise ValueError("Invalid endpoint")
        if ldap and u.path:
            raise ValueError("LDAP path is configured separately")
        if u.scheme not in (("ldaps",) if ldap else ("https",)) and not (
            loopback
            and os.getenv("EZ_DEMO") == "1"
            and u.scheme == ("ldap" if ldap else "http")
        ):
            raise ValueError("A protected endpoint is required")
        expected = ("test-ldap" if ldap else "test-http") if loopback else "service"
        if self.mode and self.mode != expected:
            raise ValueError("Source mode mismatch")
        self.mode = expected
        path = unquote(u.path)
        patterns = {
            "github": r".*/repos/[^/]+/[^/]+/contents/.+",
            "gitlab": r".*/api/v4/projects/.+/repository/files/.+",
            "jira": r".*/rest/api/3/issue/[A-Z][A-Z0-9_]*-[0-9]+",
            "confluence": r".*/rest/api/content/[0-9]+",
        }
        if self.kind in patterns and (
            not re.fullmatch(patterns[self.kind], path) or ".." in path.split("/")
        ):
            raise ValueError("Select exactly one resource")
        if self.kind in ("github", "gitlab") and not re.fullmatch(
            r"(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})", self.revision
        ):
            raise ValueError("Pin a revision")
        if self.kind in PRIVATE and not (self.readers and self.private_object_id):
            raise ValueError("Delegated access and a stable object ID are required")
        return self

    @property
    def actor(self):
        actor = f"poll/{self.kind}/{self.environment}/{self.name}"
        if self.kind in ("jira", "confluence"):
            actor += "/delegated/" + digest(
                [self.url, self.private_object_id, sorted(self.readers)]
            )
        return actor

    def allowed(self, user):
        if self.kind == "directory":
            return user == "security"
        if self.kind in ("actual", "1c-actual", "excel-actual"):
            return user == "finance"
        if self.kind in ("jira", "confluence") and who(user) not in self.readers:
            return False
        return user in ("analyst", "architect")


def private_read(feed, user):
    # A configured audience is only a local restriction. Permission comes from
    # a fresh read of the exact source object using the reader's credential.
    require(feed.allowed(user), "Источник недоступен", 404)
    suffix = who(user).replace("-", "").replace("_", "")
    token = os.getenv(f"EZ_FEED_READER_{feed.name}_{suffix}")
    require(
        token and token != os.getenv("EZ_FEED_TOKEN_" + feed.name),
        "Источник недоступен",
        404,
    )
    try:
        doc = read_http(feed, reader_token=token)
        _, _, rows, _ = project(feed, doc)
        require(
            len(rows) == 1 and rows[0]["id"] == feed.private_object_id,
            "Источник недоступен",
            404,
        )
        return doc
    except (
        httpx.HTTPError,
        HTTPException,
        TimeoutError,
        ValueError,
        TypeError,
        KeyError,
    ) as err:
        raise HTTPException(404, "Источник недоступен") from err


def can_read(feed, user, c):
    if not feed.allowed(user):
        return False
    if feed.kind not in PRIVATE:
        return True
    if configured(c, feed).paused:
        return False
    try:
        private_read(feed, user)
    except HTTPException:
        return False
    return True


def feeds():
    """An invalid entry cannot suppress another source or select a duplicate name."""
    try:
        config = json.loads(os.getenv("EZ_FEEDS", "[]"))
    except (ValueError, RecursionError):
        return []
    if not isinstance(config, list):
        return []
    names = Counter(
        item["name"]
        for item in config
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    )
    result = []
    for item in config:
        try:
            feed = Feed.model_validate(item)
        except (ValidationError, ValueError):
            continue
        if names[feed.name] == 1:
            result.append(feed)
    return result


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paused: bool
    seconds: int = Field(ge=30, le=604800)


class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    kind: Literal[
        "routes",
        "openapi",
        "kafka",
        "gateway",
        "kubernetes",
        "otel",
        "prometheus",
        "1c",
        "excel",
        "1c-actual",
        "excel-actual",
    ]
    environment: Literal["PROD", "TEST", "DEV"]
    observed_at: datetime
    content: str = Field(min_length=1, max_length=666668)
    expected: str = Field(default="", max_length=64)

    @property
    def actor(self):
        return f"file/{self.kind}/{self.environment}/{self.name}"

    @property
    def mode(self):
        return "file"


def permissions(c, user, *, write=False):
    require(user in ("security", "analyst", "architect", "finance"))
    if user == "finance":
        global_finance(c, user, write=write)


def configured(c, feed):
    options = c.execute(
        "select seconds,paused from feed_settings where actor=%s", (feed.actor,)
    ).fetchone()
    return feed.model_copy(update=options) if options else feed


def schedule(c, feed, manual=False, check=False, preview=False, requested_by=None):
    if feed.kind in PRIVATE and not (manual and requested_by):
        return None
    if manual:
        # A concurrent timer may hold the lock only while checking the deadline.
        # Wait, then recheck the active job below instead of spuriously rejecting.
        c.execute("select pg_advisory_xact_lock(hashtext(%s))", (feed.actor,))
    elif not c.execute(
        "select pg_try_advisory_xact_lock(hashtext(%s)) ok", (feed.actor,)
    ).fetchone()["ok"]:
        return None
    feed = configured(c, feed)
    if feed.paused and not manual:
        return None
    last = c.execute(
        """select status,finished+make_interval(secs=>%s)>now() recent
       from jobs where kind='poll' and actor=%s
       and status<>'cancelled' and (status in ('queued','running','retry') or not (coalesce(result,'{}'::jsonb) ?| array['check','preview_only','checked']))
       order by id desc limit 1""",
        (feed.seconds, feed.actor),
    ).fetchone()
    if last and (
        last["status"] in ("queued", "running", "retry")
        or (not manual and last["recent"])
    ):
        return None
    return enqueue(
        c,
        feed.actor,
        "poll",
        {
            "check": check,
            "preview": preview,
            "manual": manual,
            "requested_by": requested_by,
        },
        None,
    )


def tick():
    for feed in feeds():
        with tx() as c:
            if c.execute("select 1 from org").fetchone():
                schedule(c, feed)


def fetch(feed):
    if feed.kind == "directory" and urlsplit(feed.url).scheme in ("ldap", "ldaps"):
        from .directory_feed import read_ldap

        return read_ldap(feed)
    doc = read_http(feed)
    if feed.kind in ("calls", "routes", "actual", "survey", "directory"):
        require(
            doc.get("complete") is True
            and doc.get("observed_at")
            and doc.get("environment") == feed.environment,
            "Неполное чтение или неверная среда",
            422,
        )
    doc["source"] = feed.name
    return doc


def process(job, complete):
    feed = next((x for x in feeds() if x.actor == job["actor"]), None)
    require(feed, "Источник отключён", 409)
    if not job["payload"].get("manual"):
        with tx() as c:
            require(not configured(c, feed).paused, "Опрос приостановлен", 409)
    if feed.kind in PRIVATE:
        from .identity import worker_actor

        requester = job["payload"].get("requested_by")
        require(requester, "Источник недоступен", 404)
        doc = private_read(feed, worker_actor(requester))
        # Verify again even when the first network response granted access.
        doc = private_read(feed, worker_actor(requester))
    else:
        doc = fetch(feed)
    with tx() as c:
        require(
            c.execute(
                "select 1 from jobs where id=%s and attempt=%s and status='running' and lease>clock_timestamp() for update",
                (job["id"], job["attempt"]),
            ).fetchone(),
            "Опрос завершён",
            409,
        )
        # Commit the snapshot and success together. A lost lease aborts both.
        c.execute("set local statement_timeout='10s'")
        require(
            (job["payload"].get("manual") and feed.kind not in PRIVATE)
            or not configured(c, feed).paused,
            "Опрос приостановлен",
            409,
        )
        check = job["payload"].get("check")
        result = import_snapshot(
            c, feed, doc, preview=check or job["payload"].get("preview")
        )
        if check:
            result = {
                "checked": True,
                "check": True,
                "mode": feed.mode,
                "format": FORMATS[feed.kind],
            }
        require(complete(c, job, "done", result), "Время опроса истекло", 409)
        return result


def import_snapshot(c, feed, doc, preview=False):
    try:
        return persist(c, feed, doc, preview)
    except (
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        IndexError,
        OverflowError,
        InvalidOperation,
        RecursionError,
    ) as err:
        raise HTTPException(422, "Проверьте поля и версию формата источника") from err


def persist(c, feed, doc, preview):
    kind, payload, records, stamp = project(feed, doc)
    now = datetime.now(UTC)
    source = feed.name if feed.mode != "file" else "file:" + feed.name
    observed = datetime.fromisoformat(stamp) if stamp else now
    require(observed.tzinfo, "Укажите часовой пояс", 422)
    require(observed.timestamp() <= now.timestamp() + 300, "Снимок из будущего", 422)
    require(
        len(records) <= 2000
        and len(json.dumps(records, ensure_ascii=False).encode()) <= 1000000,
        "Слишком много строк снимка",
        413,
    )
    # Identity of a snapshot comes from projected data, not the time the connector ran.
    stable = {k: v for k, v in payload.items() if k not in ("observed_at", "complete")}
    signature = digest(
        [feed.actor, records, stable, stamp if kind == "calls" else None]
    )
    if feed.mode == "file" and not preview:
        require(feed.expected == signature, "Файл изменился, повторите просмотр", 409)
    previous = c.execute(
        "select observed from feed_snapshots where actor=%s order by observed desc limit 1",
        (feed.actor,),
    ).fetchone()
    require(
        not previous or previous["observed"] <= observed,
        "Снимок старше последнего успешного",
        409,
    )
    result = {
        "format": FORMATS[feed.kind],
        "mode": feed.mode,
        "observed": observed.isoformat(),
        "fingerprint": signature,
        "count": len(records),
        "sample": records[:10],
        "created": 0,
    }
    payload.update(
        source=source, environment=feed.environment, observed_at=observed.isoformat()
    )
    if kind == "directory":
        from .directory_feed import apply

        result["directory"] = apply(c, payload, preview=True)
        result["count"] = result["directory"]["users"]
    if kind == "actual":
        from .finance_import import preview_actual

        result.update(preview_actual(c, feed.name, payload))
        result["count"] = result["preview"]["rows"]
    if preview:
        return {**result, "preview_only": True}
    if kind not in PRIVATE and kind != "actual":
        result["created"] = sync(c, kind, payload, reject_older=True)
    row = c.execute(
        """insert into feed_snapshots(actor,kind,name,environment,mode,version,fingerprint,observed,summary)
        values(%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict(actor,fingerprint) do nothing returning id""",
        (
            feed.actor,
            feed.kind,
            feed.name,
            feed.environment,
            feed.mode,
            FORMATS[feed.kind],
            signature,
            observed,
            Jsonb(
                {
                    **{
                        k: v for k, v in result.items() if k not in ("input", "preview")
                    },
                    "records": records,
                }
            ),
        ),
    ).fetchone()
    result["repeated"] = not row
    if row:
        result["snapshot"] = row["id"]
    else:
        result["snapshot"] = c.execute(
            """update feed_snapshots set observed=greatest(observed,%s)
                where actor=%s and fingerprint=%s returning id""",
            (observed, feed.actor, signature),
        ).fetchone()["id"]
    return result


def formats(user):
    if user == "finance":
        return {k: v for k, v in FORMATS.items() if k in ("1c-actual", "excel-actual")}
    if user == "analyst":
        return {
            k: v
            for k, v in FORMATS.items()
            if k
            in (
                "1c",
                "excel",
                "gateway",
                "kubernetes",
                "kafka",
                "prometheus",
                "otel",
                "openapi",
                "routes",
            )
        }
    return {}


def register(api, User, DB):
    @api.get("/feed-snapshots/{id}")
    def details(id: int, offset: int = Query(default=0, ge=0), user=User, c=DB):
        permissions(c, user)
        row = c.execute(
            "select actor,kind,mode,name,environment,version,observed,loaded,summary from feed_snapshots where id=%s",
            (id,),
        ).fetchone()
        require(row, "Снимок недоступен", 404)
        actor = row.pop("actor")
        if row["mode"] == "file":
            require(row["kind"] in formats(user), "Снимок недоступен", 404)
        else:
            require(
                any(f.actor == actor and can_read(f, user, c) for f in feeds()),
                "Снимок недоступен",
                404,
            )
        records = row.pop("summary")["records"]
        return {
            **row,
            "rows": records[offset : offset + 25],
            "more": len(records) > offset + 25,
        }

    @api.get("/feed-files")
    def uploads(user=User, c=DB):
        permissions(c, user)
        options = formats(user)
        require(options)
        rows = c.execute(
            """select id,name,kind,environment,loaded,summary-'records' as summary from feed_snapshots
           where mode='file' and kind=any(%s) order by id desc limit 10""",
            (list(options),),
        ).fetchall()
        return {"formats": options, "history": rows}

    @api.post("/feed-files")
    def upload(data: Upload, user=User, c=DB):
        permissions(c, user, write=bool(data.expected))
        require(data.kind in formats(user))
        require(data.observed_at.tzinfo, "Укажите время с часовым поясом", 422)
        require(c.execute("select 1 from org").fetchone(), "Создайте организацию", 409)
        require(
            c.execute(
                "select pg_try_advisory_xact_lock(hashtext(%s)) locked", (data.actor,)
            ).fetchone()["locked"],
            "Выгрузка уже обрабатывается",
            409,
        )
        try:
            raw = base64.b64decode(data.content, validate=True)
        except ValueError as err:
            raise HTTPException(422, "Проверьте кодировку файла") from err
        require(len(raw) <= 500000, "Превышен размер файла", 413)
        doc = (
            {"workbook": raw}
            if data.kind in ("excel", "excel-actual")
            else decode(raw, allow_yaml=data.kind == "openapi")
        )
        require(
            not doc.get("partial")
            and not doc.get("nextPageToken")
            and not doc.get("truncated"),
            "Неполная выгрузка",
            422,
        )
        doc.setdefault(
            "observed_at", doc.get("ДатаВыгрузки") or data.observed_at.isoformat()
        )
        result = import_snapshot(c, data, doc, preview=not data.expected)
        if data.expected:
            event(
                c,
                user,
                "feed_import",
                {"snapshot": result["snapshot"], "created": result["created"]},
            )
        return result

    @api.post("/feeds/{name}/settings")
    def settings(name: str, data: Settings, user=User, c=DB):
        permissions(c, user, write=True)
        feed = next((x for x in feeds() if x.name == name and x.allowed(user)), None)
        require(feed and user in ("security", "finance", "architect"))
        c.execute("select pg_advisory_xact_lock(hashtext(%s))", (feed.actor,))
        c.execute(
            """insert into feed_settings(actor,seconds,paused,changed_by) values(%s,%s,%s,%s)
           on conflict(actor) do update set seconds=excluded.seconds,paused=excluded.paused,changed_by=excluded.changed_by,updated=now()""",
            (feed.actor, data.seconds, data.paused, who(user)),
        )
        if data.paused:
            c.execute(
                """update jobs set status='cancelled',lease=null,finished=now(),payload='{}',result='{"error":"Опрос приостановлен"}'
             where actor=%s and kind='poll' and status in ('queued','retry','running') and not coalesce((payload->>'manual')::boolean,false)""",
                (feed.actor,),
            )
        event(c, user, "feed_settings", {"name": name, **data.model_dump()})
        return data

    @api.get("/samples")
    def samples(source: str, environment: str, external_id: str, user=User, c=DB):
        require(user in ("analyst", "architect"))
        return c.execute(
            """select * from call_samples where source=%s and environment=%s and external_id=%s
           order by observed desc,loaded desc limit 50""",
            (source, environment, external_id),
        ).fetchall()

    @api.get("/feeds")
    def history(user=User, c=DB):
        permissions(c, user)
        result = []
        for feed in feeds():
            if not can_read(feed, user, c):
                continue
            feed = configured(c, feed)
            rows = c.execute(
                """select id,status,attempt,created,finished,available,result from jobs
              where kind='poll' and actor=%s order by id desc limit 10""",
                (feed.actor,),
            ).fetchall()
            last = c.execute(
                """select finished t,result->>'observed' observed,
                    (result->>'observed')::timestamptz+make_interval(secs=>%s)<now() stale
                    from jobs where kind='poll' and actor=%s and status='done' and result ? 'observed' and not result ? 'preview_only'
                    order by id desc limit 1""",
                (feed.seconds, feed.actor),
            ).fetchone()
            result.append(
                {
                    **feed.model_dump(exclude={"url", "readers", "private_object_id"}),
                    "format": FORMATS[feed.kind],
                    "history": rows,
                    "success": last["t"] if last else None,
                    "observed": last["observed"] if last else None,
                    "stale": last["stale"] if last else None,
                }
            )
        return result

    @api.post("/feeds/{name}")
    def poll(name: str, check: bool = False, preview: bool = False, user=User, c=DB):
        permissions(c, user, write=True)
        require(not (check and preview), "Выберите одну операцию", 422)
        feed = next((x for x in feeds() if x.name == name and x.allowed(user)), None)
        require(
            feed and (user in ("security", "analyst", "finance") or check or preview),
            "Источник недоступен",
            403,
        )
        require(can_read(feed, user, c), "Источник недоступен")
        job = schedule(
            c, feed, True, check, preview, who(user) if feed.kind in PRIVATE else None
        )
        require(job, "Уже выполняется", 409)
        event(c, user, "poll", job)
        return job
