"""Confidential OIDC client. Demo mode is a separate authentication backend."""

import json
import os
import secrets
import time
from hashlib import sha256
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from joserfc.errors import JoseError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from .core import event, require, roles, tx

COOKIE = "__Host-ezarch"
DEMO = os.getenv("EZ_DEMO") == "1"
LOCAL = os.getenv("EZ_LOCAL") == "1"
LOCAL_ISSUER = "urn:ezarch:local"
if LOCAL:
    if DEMO or os.getenv("OIDC_ISSUER") not in (None, "", LOCAL_ISSUER):
        raise RuntimeError("Выберите один режим входа")
    # The worker, directory, finance and assistant already fence grants by issuer.
    os.environ["OIDC_ISSUER"] = LOCAL_ISSUER


class Principal(str):
    def __new__(cls, role, identifier):
        p = super().__new__(cls, role)
        p.actor = str(identifier)
        return p


def digest(token):
    return sha256(token.encode()).hexdigest()


def group_policy():
    """An IdP group is an additional condition, never a license to self-provision."""
    raw = os.getenv("EZ_OIDC_ROLE_GROUPS", "").strip()
    if not raw:
        return None
    try:
        groups = json.loads(raw)
    except ValueError:
        raise RuntimeError("Проверьте соответствие групп и ролей") from None
    if (
        not isinstance(groups, dict)
        or not groups
        or any(
            name not in roles
            or not isinstance(items, list)
            or not items
            or any(
                not isinstance(item, str) or not item or item != item.strip()
                for item in items
            )
            for name, items in groups.items()
        )
    ):
        raise RuntimeError("Проверьте соответствие групп и ролей")
    return groups


def matches_groups(policy, role_name, claims):
    if policy is None:
        return True
    memberships = claims.get("groups")
    return (
        isinstance(memberships, list)
        and all(isinstance(group, str) for group in memberships)
        and not set(policy.get(role_name, ())).isdisjoint(memberships)
    )


def policy_prefix():
    policy = group_policy()
    if not policy:
        return ""
    return digest(json.dumps(policy, sort_keys=True, separators=(",", ":"))) + ":"


def session_id(token):
    # Sessions from a different group policy are not usable after a restart.
    return policy_prefix() + digest(token)


def config():
    values = {}
    for name in (
        "OIDC_ISSUER",
        "OIDC_CLIENT_ID",
        "OIDC_CLIENT_SECRET",
        "EZ_ORIGIN",
        "SESSION_SECRET",
    ):
        value = os.getenv(name)
        if not value:
            raise RuntimeError("Не задана переменная " + name)
        values[name] = value
    for key in ("OIDC_ISSUER", "EZ_ORIGIN"):
        parsed = urlsplit(values[key])
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or (key == "EZ_ORIGIN" and parsed.path)
        ):
            raise RuntimeError(
                "Нужен адрес HTTPS без параметров и учётных данных: " + key
            )
    if len(values["SESSION_SECRET"]) < 32:
        raise RuntimeError("SESSION_SECRET должен содержать не менее 32 символов")
    return values


def session(request):
    if LOCAL:
        from .local_auth import current

        with tx() as c:
            return current(c, request)
    sid = session_id(request.cookies.get(COOKIE, ""))
    with tx() as c:
        account = c.execute(
            """select p.id,p.role,s.csrf from web_sessions s join principals p on s.principal=p.id
             where s.sid=%s and s.expires>now() and p.enabled and p.issuer=%s""",
            (sid, os.environ["OIDC_ISSUER"]),
        ).fetchone()
    require(account and account["role"] in roles, "Требуется вход", 401)
    if request.method not in ("GET", "HEAD"):
        require(
            request.headers.get("origin") == os.environ["EZ_ORIGIN"]
            and secrets.compare_digest(
                account["csrf"], request.headers.get("x-csrf", "")
            )
        )
    return account


def current_sid(request):
    if LOCAL:
        from .local_auth import cookie

        return digest(request.cookies.get(cookie(), ""))
    return session_id(request.cookies.get(COOKIE, ""))


def visibility(c, user):
    from .access import scope_version

    rev = None
    if user in ("auditor", "sales_reader"):
        rev = c.execute("select (select rev from org) as rev").fetchone()["rev"]
    return scope_version(c, user), rev


def still_authorized(grant):
    user, scope = grant
    with tx() as c:
        valid = c.execute(
            """select 1 from web_sessions s join principals p on p.id=s.principal
               where s.sid=%s and s.expires>clock_timestamp() and p.id=%s
               and p.enabled and p.issuer=%s and p.role=%s""",
            (user.sid, UUID(user.actor), os.environ["OIDC_ISSUER"], str(user)),
        ).fetchone()
        if not valid:
            return 401
        if visibility(c, user) != scope:
            return 403
    return 200


async def confirm_delivery(request, response):
    # FastAPI dependencies using scope="function" have released their locks
    # by now. Check the original session, including permission changes which
    # do not modify the user's role. Do not send the stale body or its headers.
    grant = getattr(request.state, "ezarch_grant", None)
    if grant and response.status_code < 400:
        status = await run_in_threadpool(still_authorized, grant)
        if status != 200:
            return JSONResponse(
                {"detail": "Доступ изменился. Обновите страницу."}, status_code=status
            )
    return response


def check_restored(*, apply_policy=True):
    with tx() as c:
        if c.execute("select 1 from restore_hold").fetchone():
            raise RuntimeError(
                "Восстановленная копия изолирована до сверки с источником"
            )

        # A previous cookie must stay invalid when a policy is removed and
        # reinstated. Invalidate the records before accepting connections.
        if apply_policy and not (DEMO or LOCAL):
            prefix = policy_prefix()
            c.execute(
                """delete from web_sessions s using principals p
                   where s.principal=p.id and p.issuer=%s and
                     (not starts_with(s.sid,%s) or length(s.sid)<>%s)""",
                (os.environ["OIDC_ISSUER"], prefix, len(prefix) + 64),
            )


def role(request: Request):
    if DEMO:
        value = request.headers.get("x-demo")
        require(value in roles)
        return value
    require("x-demo" not in request.headers)
    row = session(request)
    user = Principal(row["role"], row["id"])
    user.sid = current_sid(request)
    with tx() as c:
        request.state.ezarch_grant = (user, visibility(c, user))
    return user


def lock_current_role(c, user):
    """Fence an already authenticated write against concurrent revocation."""
    if not hasattr(user, "actor"):
        return
    require(
        c.execute(
            """select 1 from principals
            where id=%s and issuer=%s and role=%s and enabled for share""",
            (UUID(user.actor), os.environ["OIDC_ISSUER"], str(user)),
        ).fetchone(),
        "Доступ изменился. Выполните вход заново",
        403,
    )

    if hasattr(user, "sid"):
        require(
            c.execute(
                """select 1 from web_sessions where sid=%s and principal=%s
                   and expires>clock_timestamp() for share""",
                (user.sid, UUID(user.actor)),
            ).fetchone(),
            "Сеанс завершён",
            401,
        )


def worker_actor(actor):
    if DEMO:
        require(actor in roles)
        return actor
    with tx() as c:
        row = c.execute(
            "select role from principals where enabled and id=%s and issuer=%s",
            (UUID(actor), os.environ["OIDC_ISSUER"]),
        ).fetchone()
        if not LOCAL and group_policy() is not None:
            require(
                c.execute(
                    "select 1 from web_sessions where principal=%s and expires>now() and starts_with(sid,%s)",
                    (UUID(actor), policy_prefix()),
                ).fetchone()
            )
    require(row and row["role"] in roles)
    return Principal(row["role"], actor)


def register(app):
    # Only the deployed ASGI application runs this startup check. A restored
    # database must not start serving even the setup or Demo endpoints.
    from contextlib import asynccontextmanager

    previous = app.router.lifespan_context

    @asynccontextmanager
    async def gated(application):
        await run_in_threadpool(check_restored)
        async with previous(application) as context:
            yield context

    app.router.lifespan_context = gated

    @app.get("/auth/methods", include_in_schema=False)
    def methods():
        if LOCAL:
            from .local_auth import needs_setup

            with tx() as c:
                return {"mode": "local", "bootstrap": needs_setup(c)}
        return {"mode": "demo" if DEMO else "enterprise", "bootstrap": False}

    @app.get("/auth/session", include_in_schema=False)
    def me(request: Request):
        if DEMO:
            return {"demo": True}
        row = session(request)
        return {
            **({"local": True, "login": row["login"]} if LOCAL else {}),
            "demo": False,
            "role": row["role"],
            "csrf": row["csrf"],
            "actor": row["id"],
        }

    if DEMO:
        return
    if LOCAL:
        from .local_auth import register as local_register

        local_register(app)
        return
    settings = config()
    groups = group_policy()
    issuer = settings["OIDC_ISSUER"]
    origin = settings["EZ_ORIGIN"]
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings["SESSION_SECRET"],
        session_cookie="__Host-ezarch-flow",
        max_age=300,
        https_only=True,
        same_site="lax",
    )
    provider = OAuth().register(
        "oidc",
        client_id=settings["OIDC_CLIENT_ID"],
        client_secret=settings["OIDC_CLIENT_SECRET"],
        server_metadata_url=issuer.rstrip("/") + "/.well-known/openid-configuration",
        client_kwargs={
            "scope": "openid",
            "code_challenge_method": "S256",
            "timeout": 8,
        },
    )

    @app.middleware("http")
    async def private(request, call_next):
        if request.url.scheme != "https" or str(request.base_url).rstrip("/") != origin:
            from fastapi.responses import PlainTextResponse

            return PlainTextResponse(
                "Требуется настроенный HTTPS origin", status_code=400
            )
        response = await confirm_delivery(request, await call_next(request))
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/auth/login", include_in_schema=False)
    async def login(request: Request):
        request.session.clear()
        try:
            metadata = await provider.load_server_metadata()
        except (httpx.HTTPError, OAuthError, ValueError):
            return RedirectResponse("/login?error=provider", status_code=303)
        require(
            metadata.get("issuer") == issuer
            and all(
                metadata.get(k, "").startswith("https://")
                for k in ("authorization_endpoint", "token_endpoint", "jwks_uri")
            ),
            "Некорректная конфигурация OIDC",
            503,
        )
        return await provider.authorize_redirect(request, origin + "/auth/callback")

    @app.get("/auth/callback", include_in_schema=False)
    async def callback(request: Request):
        try:
            token = await provider.authorize_access_token(request)
            claims = token.get("userinfo") if token.get("id_token") else {}
        except (OAuthError, JoseError, httpx.HTTPError, ValueError, KeyError) as e:
            if "text/html" in request.headers.get("accept", ""):
                return RedirectResponse("/login?error=retry", status_code=303)
            raise HTTPException(401, "Не удалось проверить вход") from e
        require(
            claims and claims.get("iss") == issuer and claims.get("sub"),
            "Не удалось подтвердить пользователя",
            401,
        )
        lifetime = 28800
        if groups is not None:
            expires = claims.get("exp")
            require(
                isinstance(expires, (int, float)) and expires > time.time(),
                "Войдите ещё раз",
                401,
            )
            lifetime = min(300, int(expires - time.time()))
            require(lifetime > 0, "Войдите ещё раз", 401)
        sid = secrets.token_urlsafe(32)
        with tx() as c:
            user = c.execute(
                "select id,role from principals where issuer=%s and subject=%s and enabled for share",
                (issuer, claims["sub"]),
            ).fetchone()
            if user and not matches_groups(groups, user["role"], claims):
                c.execute("delete from web_sessions where principal=%s", (user["id"],))
                event(c, str(user["id"]), "group_denied", {})
                if "text/html" in request.headers.get("accept", ""):
                    return RedirectResponse("/login?error=denied", status_code=303)
                from fastapi.responses import Response

                return Response(status_code=403)
            if (
                not user or user["role"] not in roles
            ) and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse("/login?error=denied", status_code=303)
            require(user and user["role"] in roles)
            c.execute(
                "delete from web_sessions where expires<=now() or sid=%s",
                (session_id(request.cookies.get(COOKIE, "")),),
            )
            c.execute(
                "insert into web_sessions values(%s,%s,%s,now()+make_interval(secs=>%s))",
                (session_id(sid), user["id"], secrets.token_urlsafe(32), lifetime),
            )
            event(c, str(user["id"]), "login", {})
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            COOKIE, sid, secure=True, httponly=True, samesite="lax", max_age=lifetime
        )
        return response

    @app.post("/auth/logout", include_in_schema=False)
    def logout(request: Request):
        account = session(request)
        with tx() as c:
            c.execute(
                "delete from web_sessions where sid=%s",
                (session_id(request.cookies[COOKIE]),),
            )
            event(c, str(account["id"]), "logout", {})
        from fastapi.responses import Response

        response = Response(status_code=204)
        response.delete_cookie(COOKIE, secure=True, httponly=True)
        return response
