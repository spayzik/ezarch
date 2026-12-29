"""Reproduce the interval between a protected read and its HTTP delivery."""

import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from fastapi import Depends

from apps.api import identity
from test_r13_local import PREFIX, enter, standalone  # noqa: F401


def test_revoke_after_read_before_delivery(standalone):
    app, auth = standalone
    admin = enter(app, auth, first=True)
    person = {"login": "former_finance", "password": secrets.token_urlsafe(24)}
    assert admin.post(PREFIX + "users", json={**person, "role": "finance"}).is_success
    client = enter(app, person)
    read, release = Event(), Event()

    @app.get("/api/v1/test-delivery")
    def delivery(user=Depends(identity.role)):
        assert user == "finance"
        read.set()
        assert release.wait(5)
        return {"result": "private invoice"}

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.get, "/api/v1/test-delivery")
        assert read.wait(5)
        account = next(
            x
            for x in admin.get(PREFIX + "users").json()["rows"]
            if x["login"] == person["login"]
        )
        try:
            assert admin.put(
                PREFIX + "users/" + account["id"],
                json={
                    "expected": account["version"],
                    "action": "disable",
                    "reason": "Проверка отзыва",
                },
            ).is_success
        finally:
            release.set()
        result = future.result()
    assert result.status_code == 401
    assert "private invoice" not in result.text


def test_private_download_ownership_replacement_expiry_and_isolation(standalone):
    import pytest
    from apps.api.core import tx

    app, auth = standalone
    admin = enter(app, auth, first=True)
    person = {"login": "active_finance", "password": secrets.token_urlsafe(24)}
    assert admin.post(PREFIX + "users", json={**person, "role": "finance"}).is_success
    client, other = enter(app, person), enter(app, person)

    assert client.post("/api/v1/portfolio/download").status_code == 409
    analyst = {"login": "setup_analyst", "password": secrets.token_urlsafe(24)}
    assert admin.post(PREFIX + "users", json={**analyst, "role": "analyst"}).is_success
    assert (
        enter(app, analyst)
        .post("/api/v1/setup", json={"name": "Тест", "domain": "Учёт"})
        .is_success
    )

    def create():
        response = client.post("/api/v1/portfolio/download")
        assert response.is_success
        return "/api/v1/downloads/" + response.json()["id"]

    link = create()
    assert client.get(link).content.startswith(b"\xef\xbb\xbf")
    assert other.get(link).status_code == 404
    replacement = create()
    assert client.get(link).status_code == 404
    with tx() as c:
        c.execute("update pending_downloads set valid_until=now()")
    assert client.get(replacement).status_code == 404
    link = create()
    try:
        with tx() as c:
            c.execute("select quarantine_restore()")
            assert not c.execute("select 1 from pending_downloads").fetchone()
            assert not c.execute("select 1 from web_sessions").fetchone()
        with pytest.raises(RuntimeError, match="изолирована"):
            identity.check_restored()
        assert client.get(link).status_code == 401
    finally:
        with tx() as c:
            c.execute("delete from restore_hold")


def test_stale_grant_cannot_commit_after_session_end(standalone):
    from apps.api.core import tx

    app, auth = standalone
    admin = enter(app, auth, first=True)
    person = {"login": "expired_finance", "password": secrets.token_urlsafe(24)}
    assert admin.post(PREFIX + "users", json={**person, "role": "finance"}).is_success
    client = enter(app, person)
    read, release, recorded = Event(), Event(), Event()

    @app.post("/api/v1/test-write")
    def delayed_write(user=Depends(identity.role)):
        read.set()
        assert release.wait(5)
        with tx() as c:
            identity.lock_current_role(c, user)
            recorded.set()
        return {"ok": True}

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.post, "/api/v1/test-write")
        assert read.wait(5)
        account = next(
            x
            for x in admin.get(PREFIX + "users").json()["rows"]
            if x["login"] == person["login"]
        )
        try:
            assert admin.put(
                PREFIX + "users/" + account["id"],
                json={
                    "expected": account["version"],
                    "action": "revoke",
                    "reason": "Проверка старого сеанса",
                },
            ).is_success
        finally:
            release.set()
        result = future.result()
    assert result.status_code == 401
    assert not recorded.is_set()
