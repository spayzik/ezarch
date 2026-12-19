"""Operator-managed endpoints. Neither the UI nor a job can supply a URL."""

import json
import os
import time
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from .core import event, require, tx
from .discovery import sync
from .jobs import enqueue


class Feed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    kind: Literal["calls", "routes", "openapi", "directory", "survey", "actual"]
    environment: Literal["PROD", "TEST", "DEV"]
    url: str
    seconds: int = Field(default=3600, ge=30, le=604800)

    @model_validator(mode="after")
    def endpoint(self):
        u = urlsplit(self.url)
        if (
            not u.hostname
            or u.username is not None
            or u.fragment
            or u.query
            or not (
                u.scheme == "https"
                or (
                    u.scheme == "http"
                    and u.hostname in ("127.0.0.1", "::1")
                    and os.getenv("EZ_DEMO") == "1"
                )
            )
        ):
            raise ValueError("Invalid endpoint")
        return self

    @property
    def actor(self):
        return f"poll/{self.kind}/{self.environment}/{self.name}"

    def allowed(self, user):
        if self.kind == "actual":
            return user == "finance"
        return (
            user == "security"
            if self.kind == "directory"
            else user in ("analyst", "architect")
        )


def feeds():
    try:
        items = TypeAdapter(list[Feed]).validate_json(os.getenv("EZ_FEEDS", "[]"))
        if len({x.name for x in items}) == len(items):
            return items
    except (ValidationError, ValueError):
        pass
    return []


def schedule(c, feed, manual=False, check=False):
    if not c.execute(
        "select pg_try_advisory_xact_lock(hashtext(%s)) ok", (feed.actor,)
    ).fetchone()["ok"]:
        return None
    last = c.execute(
        """select status,finished+make_interval(secs=>%s)>now() recent
       from jobs where kind='poll' and actor=%s order by id desc limit 1""",
        (feed.seconds, feed.actor),
    ).fetchone()
    if last and (
        last["status"] in ("queued", "running", "retry")
        or (not manual and last["recent"])
    ):
        return None
    return enqueue(c, feed.actor, "poll", {"check": check}, None)


def tick():
    for feed in feeds():
        with tx() as c:
            if c.execute("select 1 from org").fetchone():
                schedule(c, feed)


def fetch(feed):
    token = os.getenv("EZ_FEED_TOKEN_" + feed.name)
    headers = {"Accept-Encoding": "identity"}
    if token:
        headers["Authorization"] = "Bearer " + token
    start = time.monotonic()
    with httpx.stream(
        "GET",
        feed.url,
        headers=headers,
        timeout=4,
        trust_env=False,
        follow_redirects=False,
    ) as response:
        response.raise_for_status()
        require(
            response.status_code == 200
            and response.headers.get("content-encoding", "identity") == "identity",
            "Неполное чтение",
            422,
        )
        raw = bytearray()
        for block in response.iter_raw():
            if time.monotonic() - start > 10:
                raise TimeoutError
            require(len(raw) + len(block) <= 500000, "Превышен лимит", 413)
            raw.extend(block)
    doc = json.loads(raw)
    require(
        isinstance(doc, dict)
        and doc.get("complete") is True
        and doc.get("observed_at")
        and doc.get("environment") == feed.environment,
        "Неполное чтение или неверная среда",
        422,
    )
    require(
        datetime.fromisoformat(doc["observed_at"]).tzinfo, "Укажите часовой пояс", 422
    )
    doc["source"] = feed.name
    return doc


def process(job):
    feed = next((x for x in feeds() if x.actor == job["actor"]), None)
    require(feed, "Источник отключён", 409)
    doc = fetch(feed)
    with tx() as c:
        require(
            c.execute(
                "select 1 from jobs where id=%s and attempt=%s and status='running' and lease>now() for update",
                (job["id"], job["attempt"]),
            ).fetchone(),
            "Опрос завершён",
            409,
        )
        if job["payload"].get("check"):
            return {"checked": True}
        previous = c.execute(
            """select result->>'observed' stamp from jobs where actor=%s and kind='poll'
          and status='done' and result ? 'observed' order by id desc limit 1""",
            (feed.actor,),
        ).fetchone()
        require(
            not previous
            or datetime.fromisoformat(previous["stamp"])
            <= datetime.fromisoformat(doc["observed_at"]),
            "Снимок старше последнего успешного",
            409,
        )
        if feed.kind == "actual":
            from .finance_import import preview_actual

            return {**preview_actual(c, feed.name, doc), "observed": doc["observed_at"]}
        return {"created": sync(c, feed.kind, doc), "observed": doc["observed_at"]}


def register(api, User, DB):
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
        require(user in ("security", "analyst", "architect", "finance"))
        result = []
        for feed in feeds():
            if not feed.allowed(user):
                continue
            rows = c.execute(
                """select id,status,attempt,created,finished,result from jobs
              where kind='poll' and actor=%s order by id desc limit 10""",
                (feed.actor,),
            ).fetchall()
            last = c.execute(
                "select max(finished) t from jobs where kind='poll' and actor=%s and status='done' and not result ? 'checked'",
                (feed.actor,),
            ).fetchone()
            result.append(
                {
                    **feed.model_dump(exclude={"url"}),
                    "history": rows,
                    "success": last["t"],
                }
            )
        return result

    @api.post("/feeds/{name}")
    def poll(name: str, check: bool = False, user=User, c=DB):
        feed = next((x for x in feeds() if x.name == name and x.allowed(user)), None)
        require(
            feed and user in ("security", "analyst", "finance"),
            "Источник недоступен",
            403,
        )
        job = schedule(c, feed, True, check)
        require(job, "Уже выполняется", 409)
        event(c, user, "poll", job)
        return job
