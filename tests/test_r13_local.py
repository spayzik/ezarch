"""Only synthetic local users in the disposable pytest database."""

import secrets
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.api import errors, identity, local_auth
from apps.api.core import tx
from apps.api.main import api

ORIGIN = "http://127.0.0.1:56722"
PREFIX = "/auth/local/"


@pytest.fixture
def standalone(monkeypatch, reset):
    with tx() as c:
        c.execute("truncate local_login_limits")
    token = secrets.token_urlsafe(34)
    monkeypatch.setattr(identity, "DEMO", False)
    monkeypatch.setattr(identity, "LOCAL", True)
    monkeypatch.setenv("OIDC_ISSUER", identity.LOCAL_ISSUER)
    monkeypatch.setenv("EZ_ORIGIN", ORIGIN)
    monkeypatch.setenv("EZ_SETUP_TOKEN", token)
    app = FastAPI()
    identity.register(app)
    errors.register(app)
    app.include_router(api)
    return app, {
        "login": "operator",
        "password": secrets.token_urlsafe(24),
        "token": token,
    }


def browser(app):
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})


def enter(app, auth, *, first=False):
    client = browser(app)
    item = client.post(PREFIX + ("bootstrap" if first else "login"), json=auth)
    assert item.status_code == 200
    assert "HttpOnly" in item.headers["set-cookie"]
    assert item.json() == client.get("/auth/session").json()
    client.headers["X-CSRF"] = item.json()["csrf"]
    return client


def test_installation_mutex_and_isolation(standalone):
    app, auth = standalone
    client = browser(app)
    assert client.get("/auth/methods").json() == {"mode": "local", "bootstrap": True}
    assert client.get("/auth/session").status_code == 401
    assert (
        client.get("/api/v1/state", headers={"X-Demo": "director"}).status_code == 403
    )
    url = PREFIX + "bootstrap"
    assert (
        client.post(
            url, json=auth, headers={"Origin": "http://other.invalid"}
        ).status_code
        == 403
    )
    assert (
        client.post(url, json=auth, headers={"Host": "other.invalid"}).status_code
        == 400
    )
    assert client.post(url, json={**auth, "token": "wrong"}).status_code == 403
    invalid = client.post(url, json={**auth, "password": "tiny"})
    assert invalid.status_code == 422 and auth["token"] not in invalid.text

    def first(i):
        return (
            browser(app).post(url, json={**auth, "login": "first" + str(i)}).status_code
        )

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(first, range(2))) == [200, 409]
    assert client.get("/auth/methods").json()["bootstrap"] is False
    assert client.post(url, json=auth).status_code == 409
    with tx() as c:
        rows = c.execute("select role,local_hash from principals").fetchall()
        assert len(rows) == 1 and rows[0]["role"] == "security"
        assert rows[0]["local_hash"].startswith("$argon2id$")
        assert local_auth.HASHER.verify(rows[0]["local_hash"], auth["password"])
        log = str(c.execute("select * from events").fetchall())
        assert all(auth[k] not in log for k in ("password", "token"))


def test_role_change_revokes_sessions_and_jobs(standalone):
    app, auth = standalone
    admin = enter(app, auth, first=True)
    users = PREFIX + "users"
    personal = {"login": "Analyst", "password": secrets.token_urlsafe(24)}
    data = {**personal, "role": "analyst"}
    assert admin.post(users, json=data, headers={"X-CSRF": "bad"}).status_code == 403
    assert admin.post(users, json={**data, "role": "security"}).status_code == 403
    assert admin.post(users, json=data).is_success
    assert admin.post(users, json={**data, "login": "analyst"}).status_code == 409
    a, b = enter(app, personal), enter(app, personal)
    assert a.get(users).status_code == 403
    assert a.post(users, json=data).status_code == 403
    assert (
        a.post(
            "/api/v1/setup", json={"name": "Test", "domain": "D", "demo": True}
        ).status_code
        == 403
    )
    assert (
        a.post("/api/v1/setup", json={"name": "Test", "domain": "D"}).status_code == 200
    )
    job = a.post("/api/v1/imports", json={"files": {}}).json()["id"]

    def account():
        return next(
            r for r in admin.get(users).json()["rows"] if r["login"] == "analyst"
        )

    target = account()
    assert target["sessions"] == 2
    path = users + "/" + target["id"]

    def decision(action, **values):
        return admin.put(
            path,
            json={
                "expected": account()["version"],
                "reason": "Назначение",
                "action": action,
                **values,
            },
        )

    assert decision("role", role="security").status_code == 403
    assert decision("role", role="reader").is_success
    assert decision("disable", expected=target["version"]).status_code == 412
    for client in (a, b):
        assert client.get("/auth/session").status_code == 401
        assert client.get("/api/v1/state").status_code == 401
    with tx() as c:
        assert (
            c.execute("select status from jobs where id=%s", (job,)).fetchone()[
                "status"
            ]
            == "cancelled"
        )
    assert account()["sessions"] == 0
    assert enter(app, personal).get("/auth/session").json()["role"] == "reader"
    assert decision("disable").is_success
    assert browser(app).post(PREFIX + "login", json=personal).status_code == 401
    assert decision("enable").is_success
    a = enter(app, personal)
    assert decision("revoke").is_success and a.get("/auth/session").status_code == 401
    new = secrets.token_urlsafe(22)
    assert decision("reset", password=new).is_success
    assert browser(app).post(PREFIX + "login", json=personal).status_code == 401
    a = enter(app, {**personal, "password": new})
    assert a.post("/auth/logout").status_code == 204
    assert a.get("/auth/session").status_code == 401


def test_change_password_attempt_window_expiry_and_recovery(standalone, monkeypatch):
    app, auth = standalone
    admin = enter(app, auth, first=True)
    auth.pop("token")
    prior = enter(app, auth)
    new = secrets.token_urlsafe(24)
    assert (
        admin.post(
            PREFIX + "password", json={"current": "wrong", "password": new}
        ).status_code
        == 403
    )
    assert admin.post(
        PREFIX + "password", json={"current": auth["password"], "password": new}
    ).is_success
    for a in (prior, admin):
        assert a.get("/auth/session").status_code == 401
    for _ in range(5):
        assert browser(app).post(PREFIX + "login", json=auth).status_code == 401
    auth["password"] = new
    assert browser(app).post(PREFIX + "login", json=auth).status_code == 429
    with tx() as c:
        c.execute("update local_login_limits set until_at=now()-interval '1 second'")
    admin = enter(app, auth)
    assert admin.post(PREFIX + "revoke", json={}).is_success
    assert admin.get("/auth/session").status_code == 401
    admin = enter(app, auth)
    with tx() as c:
        c.execute("update web_sessions set expires=now()-interval '1 second'")
    assert admin.get("/auth/session").status_code == 401
    admin = enter(app, auth)
    monkeypatch.setenv("EZ_LOCAL", "1")
    monkeypatch.setenv("EZ_DEMO", "0")
    restored = secrets.token_urlsafe(25)
    monkeypatch.setattr(local_auth, "getpass", lambda prompt: restored)
    local_auth.recover()
    assert admin.get("/auth/session").status_code == 401
    assert enter(app, {**auth, "password": restored}).get("/auth/session").is_success


def test_local_refuses_plain_http_off_loopback(standalone, monkeypatch):
    monkeypatch.setenv("EZ_ORIGIN", "http://server.invalid")
    with pytest.raises(RuntimeError):
        identity.register(FastAPI())
