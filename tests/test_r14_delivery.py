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
