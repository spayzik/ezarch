"""Standalone accounts. Only enabled on an isolated loopback or HTTPS origin."""

import os
import secrets
from contextlib import contextmanager
from getpass import getpass
from threading import BoundedSemaphore
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .core import event, require, roles, tx
from .identity import LOCAL_ISSUER, digest

MANAGED = [v for v in roles if v != "security"]
HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1, type=Type.ID)
HASH_SLOTS = BoundedSemaphore(2)
LIFETIME = 8 * 3600
Login = Annotated[str, Field(pattern=r"^[a-zA-Z0-9._-]{3,64}$")]
Password = Annotated[SecretStr, Field(min_length=12, max_length=128)]


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Form):
    login: Login
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class Bootstrap(Credentials):
    password: Password
    token: Annotated[SecretStr, Field(min_length=1, max_length=256)]


class NewAccount(Credentials):
    password: Password
    role: str


class PasswordChange(Form):
    current: Annotated[SecretStr, Field(min_length=1, max_length=128)]
    password: Password


class Decision(Form):
    expected: str = Field(pattern=r"^[0-9]{1,10}$")
    action: Literal["disable", "enable", "revoke", "reset", "role"]
    reason: str = Field(min_length=3, max_length=200)
    password: Password | None = None
    role: str | None = None


@contextmanager
def hashing():
    if not HASH_SLOTS.acquire(timeout=3):
        raise HTTPException(503, "Система занята, повторите вход позже")
    try:
        yield
    finally:
        HASH_SLOTS.release()


def encode(password):
    value = password.get_secret_value()
    require(
        len(value.strip()) >= 12 and "\x00" not in value,
        "Введите пароль из 12–128 знаков",
        422,
    )
    with hashing():
        return HASHER.hash(value)


def matches(encoded, password):
    with hashing():
        try:
            return HASHER.verify(encoded, password.get_secret_value())
        except (InvalidHashError, VerificationError):
            return False


def cookie():
    origin = urlsplit(os.environ["EZ_ORIGIN"])
    return (
        "__Host-ezarch-local"
        if origin.scheme == "https"
        else f"ezarch-local-{origin.port or 80}"
    )


def current(c, request, *, lock=False):
    require("x-demo" not in request.headers)
    row = c.execute(
        """select p.id,p.role,p.subject login,s.csrf
           from web_sessions s join principals p on p.id=s.principal
           where s.sid=%s and s.expires>now() and p.enabled and p.issuer=%s and p.local_hash is not null"""
        + (" for update of p,s" if lock else ""),
        (digest(request.cookies.get(cookie(), "")), LOCAL_ISSUER),
    ).fetchone()
    require(row and row["role"] in roles, "Требуется вход", 401)
    if request.method not in ("GET", "HEAD"):
        require(
            request.headers.get("origin") == os.environ["EZ_ORIGIN"]
            and secrets.compare_digest(
                row["csrf"].encode(), request.headers.get("x-csrf", "").encode()
            )
        )
    return row


def manager(c, request):
    actor = current(c, request, lock=True)
    require(actor["role"] == "security")
    return str(actor["id"])


def needs_setup(c):
    return not c.execute(
        "select 1 from principals union all select 1 from org limit 1"
    ).fetchone()


def issue(c, request, response, principal):
    sid = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    c.execute(
        "delete from web_sessions where expires<=now() or sid=%s",
        (digest(request.cookies.get(cookie(), "")),),
    )
    c.execute(
        "insert into web_sessions(sid,principal,csrf,expires) values(%s,%s,%s,now()+make_interval(secs=>%s))",
        (digest(sid), principal["id"], csrf, LIFETIME),
    )
    event(c, str(principal["id"]), "login", {})
    response.set_cookie(
        cookie(),
        sid,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        max_age=LIFETIME,
    )
    return {
        "demo": False,
        "local": True,
        "actor": principal["id"],
        "login": principal["login"],
        "role": principal["role"],
        "csrf": csrf,
    }


def reserve(request, login):
    # Commit a slot before Argon2. Parallel requests cannot race the threshold.
    addr = request.client.host if request.client else "unknown"
    keys = [(digest("host:" + addr), 60), (digest("user:" + login), 5)]
    reserved = []
    with tx() as c:
        c.execute("delete from local_login_limits where until_at<=now()")
        for key, limit in keys:
            row = c.execute(
                """insert into local_login_limits values(%s,now()+interval '15 minutes',1)
                   on conflict(bucket) do update set attempts=local_login_limits.attempts+1
                   where local_login_limits.attempts<%s returning until_at""",
                (key, limit),
            ).fetchone()
            if not row:
                event(c, "local", "login_throttled", {})
                break
            reserved.append((key, row["until_at"]))
        else:
            return reserved
    raise HTTPException(429, "Слишком много попыток. Повторите вход через 15 минут.")


def release(c, keys):
    # A successful request releases just its reservation, not concurrent
    # failures or slots from a later window.
    for key, until in keys:
        row = c.execute(
            "select attempts from local_login_limits where bucket=%s and until_at=%s for update",
            (key, until),
        ).fetchone()
        if row and row["attempts"] == 1:
            c.execute("delete from local_login_limits where bucket=%s", (key,))
        elif row:
            c.execute(
                "update local_login_limits set attempts=attempts-1 where bucket=%s",
                (key,),
            )


def create(c, login, password, role):
    row = c.execute(
        """insert into principals(issuer,subject,role,local_hash) values(%s,%s,%s,%s)
           on conflict(issuer,subject) do nothing returning id,subject login,role""",
        (LOCAL_ISSUER, login.lower(), role, encode(password)),
    ).fetchone()
    require(row, "Этот логин уже используется", 409)
    c.execute(
        "insert into people(principal,display_name,team) values(%s,%s,%s)",
        (row["id"], login, "Локальный реестр"),
    )
    return row


def reset(c, principal, password):
    c.execute(
        "update principals set local_hash=%s where id=%s",
        (encode(password), principal["id"]),
    )
    c.execute("delete from web_sessions where principal=%s", (principal["id"],))
    c.execute(
        "delete from local_login_limits where bucket=%s",
        (digest("user:" + principal["login"]),),
    )


def register(app):
    origin = os.environ.get("EZ_ORIGIN", "")
    url = urlsplit(origin)
    if (
        not url.hostname
        or url.path
        or url.query
        or url.fragment
        or url.username
        or url.password
        or not (
            url.scheme == "https"
            or (
                url.scheme == "http"
                and url.hostname in ("127.0.0.1", "localhost", "::1")
            )
        )
    ):
        raise RuntimeError("Требуется локальный или защищённый адрес EZ_ORIGIN")
    setup_token = os.environ.get("EZ_SETUP_TOKEN", "")
    if len(setup_token) < 32:
        raise RuntimeError(
            "Нужен уникальный EZ_SETUP_TOKEN длиной не менее 32 символов"
        )
    dummy = HASHER.hash(secrets.token_urlsafe(32))
    router = APIRouter(prefix="/auth/local", include_in_schema=False)

    @app.middleware("http")
    async def private(request, call_next):
        health = (
            request.method == "GET"
            and request.url.path == "/api/v1/ready"
            and request.client is not None
            and request.client.host in ("127.0.0.1", "::1")
            and request.url.hostname in ("127.0.0.1", "::1")
        )
        if not health and str(request.base_url).rstrip("/") != origin:
            return PlainTextResponse("Проверьте адрес приложения", 400)
        if "x-demo" in request.headers or (
            request.method not in ("GET", "HEAD")
            and request.headers.get("origin") != origin
        ):
            return PlainTextResponse("Запрос отклонён", 403)
        from .identity import confirm_delivery

        response = await confirm_delivery(request, await call_next(request))
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @router.post("/bootstrap")
    def bootstrap(request: Request, response: Response, data: Bootstrap):
        with tx() as c:
            require(needs_setup(c), "Администратор уже создан", 409)
        # Separate the setup window from all valid login names.
        keys = reserve(request, ":setup")
        if not secrets.compare_digest(
            data.token.get_secret_value().encode(), setup_token.encode()
        ):
            with tx() as c:
                event(c, "local", "bootstrap_denied", {})
            raise HTTPException(403, "Неверный код активации")
        with tx() as c:
            c.execute("lock table principals in share row exclusive mode")
            require(needs_setup(c), "Администратор уже создан", 409)
            release(c, keys)
            admin = create(c, data.login, data.password, "security")
            event(c, str(admin["id"]), "local_bootstrap", {})
            return issue(c, request, response, admin)

    @router.post("/login")
    def login(request: Request, response: Response, data: Credentials):
        login = data.login.lower()
        keys = reserve(request, login)
        with tx() as c:
            row = c.execute(
                "select id,local_hash from principals where subject=%s and issuer=%s and enabled",
                (login, LOCAL_ISSUER),
            ).fetchone()
        valid = matches(
            row["local_hash"] if row and row["local_hash"] else dummy, data.password
        )
        with tx() as c:
            if valid and row:
                account = c.execute(
                    """select id,subject login,role from principals where id=%s and local_hash=%s
                     and enabled and issuer=%s and subject=%s for update""",
                    (row["id"], row["local_hash"], LOCAL_ISSUER, login),
                ).fetchone()
                if account and account["role"] in roles:
                    release(c, keys)
                    return issue(c, request, response, account)
            event(c, str(row["id"]) if row else "local", "login_failed", {})
        raise HTTPException(401, "Проверьте логин и пароль")

    @router.get("/users")
    def users(request: Request):
        with tx() as c:
            manager(c, request)
            rows = c.execute(
                """select id,subject login,role,enabled,xmin::text as version,
                   (select count(*) from web_sessions s where s.principal=p.id and s.expires>now()) sessions
                   from principals p where issuer=%s and local_hash is not null order by subject""",
                (LOCAL_ISSUER,),
            ).fetchall()
            return {"roles": MANAGED, "rows": rows}

    @router.post("/users")
    def add(request: Request, data: NewAccount):
        with tx() as c:
            actor = manager(c, request)
            require(data.role in MANAGED, "Эта роль недоступна", 403)
            row = create(c, data.login, data.password, data.role)
            event(
                c, actor, "local_add", {"principal": str(row["id"]), "role": data.role}
            )
        return {"ok": True}

    @router.put("/users/{id}")
    def change(request: Request, id: UUID, data: Decision):
        with tx() as c:
            actor = manager(c, request)
            require(str(id) != actor)
            row = c.execute(
                """select id,subject login,role,enabled,xmin::text as version
                   from principals where id=%s and issuer=%s and local_hash is not null for update""",
                (id, LOCAL_ISSUER),
            ).fetchone()
            require(row and row["role"] in MANAGED, "Пользователь недоступен", 404)
            require(
                row["version"] == data.expected,
                "Данные изменились. Обновите список",
                412,
            )
            require(
                len(data.reason.strip()) >= 3 and "\x00" not in data.reason,
                "Укажите причину",
                422,
            )
            action = data.action
            if action == "reset":
                require(data.password is not None, "Введите новый пароль", 422)
                reset(c, row, data.password)
            elif action == "revoke":
                c.execute("delete from web_sessions where principal=%s", (id,))
            elif action == "role":
                require(data.role in MANAGED, "Эта роль недоступна", 403)
                require(data.role != row["role"], "Роль не изменилась", 409)
                c.execute("update principals set role=%s where id=%s", (data.role, id))
            else:
                require(
                    row["enabled"] != (action == "enable"),
                    "Состояние уже изменено",
                    409,
                )
                c.execute(
                    "update principals set enabled=%s where id=%s",
                    (action == "enable", id),
                )
            event(
                c,
                actor,
                "local_" + action,
                {
                    "principal": str(id),
                    "previous": row["role"],
                    "role": data.role if action == "role" else row["role"],
                    "reason": data.reason.strip(),
                },
            )
        return {"ok": True}

    @router.post("/password")
    def password(request: Request, data: PasswordChange, response: Response):
        with tx() as c:
            user = current(c, request)
        keys = reserve(request, user["login"])
        with tx() as c:
            user = current(c, request, lock=True)
            encoded = c.execute(
                "select local_hash from principals where id=%s", (user["id"],)
            ).fetchone()["local_hash"]
            if matches(encoded, data.current):
                require(
                    data.current.get_secret_value() != data.password.get_secret_value(),
                    "Введите другой пароль",
                    422,
                )
                release(c, keys)
                reset(c, user, data.password)
                event(c, str(user["id"]), "password_changed", {})
                response.delete_cookie(
                    cookie(), secure=request.url.scheme == "https", httponly=True
                )
                return {"ok": True}
            event(c, str(user["id"]), "password_denied", {})
        raise HTTPException(403, "Проверьте текущий пароль")

    @router.post("/revoke")
    def revoke(request: Request, response: Response):
        with tx() as c:
            actor = current(c, request, lock=True)["id"]
            c.execute("delete from web_sessions where principal=%s", (actor,))
            event(c, str(actor), "sessions_revoked", {})
        response.delete_cookie(
            cookie(), secure=request.url.scheme == "https", httponly=True
        )
        return {"ok": True}

    @app.post("/auth/logout", include_in_schema=False)
    def logout(request: Request):
        with tx() as c:
            user = current(c, request, lock=True)
            c.execute(
                "delete from web_sessions where sid=%s",
                (digest(request.cookies[cookie()]),),
            )
            event(c, str(user["id"]), "logout", {})
        response = Response(status_code=204)
        response.delete_cookie(
            cookie(), secure=request.url.scheme == "https", httponly=True
        )
        return response

    app.include_router(router)


def recover():
    if os.getenv("EZ_LOCAL") != "1" or os.getenv("EZ_DEMO") != "0":
        raise SystemExit("Требуется автономный режим")
    value = getpass("Новый пароль администратора: ")
    if not 12 <= len(value.strip()) <= len(value) <= 128 or value != getpass(
        "Повторите пароль: "
    ):
        raise SystemExit("Проверьте длину и совпадение паролей")
    with tx() as c:
        row = c.execute(
            """select id,subject login from principals where issuer=%s and role='security'
               and local_hash is not null and enabled for update""",
            (LOCAL_ISSUER,),
        ).fetchall()
        if len(row) != 1:
            raise SystemExit("Нет единственного активного администратора")
        reset(c, row[0], SecretStr(value))
        event(
            c, "operator", "administrator_recovered", {"principal": str(row[0]["id"])}
        )


if __name__ == "__main__":
    import sys

    if sys.argv[1:] != ["recover"]:
        raise SystemExit("Используйте python -m apps.api.local_auth recover")
    recover()
