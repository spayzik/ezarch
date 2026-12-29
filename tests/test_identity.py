import secrets
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import RSAKey

from apps.api import identity
from apps.api.core import tx
from apps.api.main import api

issuer = "https://identity.test"
origin = "https://catalog.test"


@pytest.fixture
def login(monkeypatch):
    monkeypatch.setattr(identity, "DEMO", False)
    for k, v in {
        "OIDC_ISSUER": issuer,
        "EZ_ORIGIN": origin,
        "OIDC_CLIENT_ID": "catalog",
        "OIDC_CLIENT_SECRET": secrets.token_urlsafe(32),
        "SESSION_SECRET": secrets.token_urlsafe(32),
    }.items():
        monkeypatch.setenv(k, v)
    app = FastAPI()
    identity.register(app)
    app.include_router(api)
    key = RSAKey.generate_key(parameters={"kid": "fixture"})
    claims = {}

    async def transport(self, req):
        assert req.url.host == "identity.test"
        if req.url.path == "/.well-known/openid-configuration":
            data = {
                "issuer": issuer,
                "authorization_endpoint": issuer + "/authorize",
                "token_endpoint": issuer + "/token",
                "jwks_uri": issuer + "/keys",
                "id_token_signing_alg_values_supported": ["RS256"],
            }
        elif req.url.path == "/keys":
            data = {"keys": [key.as_dict(private=False)]}
        else:
            assert req.url.path == "/token" and b"code_verifier=" in req.content
            token = jwt.encode({"alg": "RS256", "kid": "fixture"}, claims, key)
            data = {
                "id_token": token,
                "access_token": secrets.token_urlsafe(20),
                "token_type": "Bearer",
            }
        return httpx.Response(200, json=data)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", transport)

    def enter(subject, role="reader", deny=False):
        if role:
            with tx() as c:
                c.execute(
                    "insert into principals(issuer,subject,role) values(%s,%s,%s)",
                    (issuer, subject, role),
                )
        client = TestClient(app, base_url=origin, follow_redirects=False)
        auth = client.get("/auth/login")
        params = parse_qs(urlsplit(auth.headers["location"]).query)
        assert params["code_challenge_method"] == ["S256"]
        now = int(time.time())
        claims.update(
            iss=issuer,
            aud="catalog",
            groups=["/Architecture"],
            sub=subject,
            exp=now + 120,
            iat=now,
            nonce=params["nonce"][0],
        )
        callback = client.get(
            "/auth/callback", params={"state": params["state"][0], "code": "test-only"}
        )
        if deny:
            assert callback.status_code == 403
            return
        assert callback.status_code == 303, callback.text
        assert (
            "HttpOnly" in callback.headers["set-cookie"]
            and "Secure" in callback.headers["set-cookie"]
        )
        client.headers.update(
            {"Origin": origin, "X-CSRF": client.get("/auth/session").json()["csrf"]}
        )
        return client

    return enter


def test_login_logout_and_disable(login):
    login("unassigned", None, True)
    client = login("first", "analyst")
    assert (
        client.get("/api/v1/state", headers={"X-Demo": "director"}).status_code == 403
    )
    assert (
        client.post(
            "/api/v1/setup",
            json={"name": "Test", "domain": "D"},
            headers={"X-CSRF": "wrong"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/setup", json={"name": "Test", "domain": "D", "demo": True}
        ).status_code
        == 403
    )
    assert (
        client.post("/api/v1/setup", json={"name": "Test", "domain": "D"}).status_code
        == 200
    )
    other = login("second", "analyst")
    job = client.post("/api/v1/imports", json={"files": {}}).json()["id"]
    assert other.get(f"/api/v1/jobs/{job}").status_code == 404
    assert other.post("/auth/logout").status_code == 204
    assert other.get("/api/v1/state").status_code == 401
    with tx() as c:
        c.execute("update principals set enabled=false where subject='first'")
    assert client.get("/api/v1/state").status_code == 401


def test_disabled_reviewer(login):
    analyst = login("author", "analyst")
    analyst.post("/api/v1/setup", json={"name": "Test", "domain": "D"})
    record = {
        "external_id": "A",
        "name": "Demo",
        "purpose": "test",
        "domain": "D",
        "owner_group": "test",
    }
    result = analyst.post("/api/v1/changes?kind=systems&base=0", json=record)
    path = f"/api/v1/changes/{result.json()['id']}/"
    assert analyst.post(path + "submit").is_success
    assert login("sender", "sender").post(path + "review").is_success
    assert login("receiver", "receiver").post(path + "review").is_success
    with tx() as c:
        c.execute("update principals set enabled=false where subject='receiver'")
    assert login("publisher", "architect").post(path + "publish").status_code == 409


def test_directory_revocation(login, monkeypatch):
    from uuid import uuid4

    first = login("first", "analyst")
    other = login("second", "analyst")
    security = login("admin", "security")
    guid = str(uuid4())
    data = {
        "source": "local-directory",
        "observed_at": "2026-01-01T10:00:00Z",
        "users": [{"account": "second", "objectGUID": guid, "enabled": True}],
    }
    url = "/api/v1/sources/directory"
    assert first.post(url, json=data).status_code == 403
    assert security.post(url, json=data).is_success
    with tx() as c:
        assert (
            c.execute(
                "select count(*) n from principals where object_guid is not null"
            ).fetchone()["n"]
            == 0
        )
    from apps.api import provision

    answers = iter(["first", "local-directory", guid])
    monkeypatch.setenv("EZ_DEMO", "0")
    monkeypatch.setattr("sys.argv", ["provision", "analyst", "--bind-directory"])
    monkeypatch.setattr(provision, "getpass", lambda prompt: next(answers))
    provision.main()
    assert first.get("/api/v1/state").status_code == 401
    first = login("first", None)
    data["users"][0]["enabled"] = False
    data["observed_at"] = "2025-01-01T10:00:00Z"
    assert security.post(url, json=data).is_success
    assert first.get("/api/v1/state").is_success
    data["observed_at"] = "2026-02-01T10:00:00Z"
    assert security.post(url, json=data).is_success
    assert first.get("/api/v1/state").status_code == 401
    assert other.get("/api/v1/state").is_success
    assert security.get("/api/v1/directory").json()[0]["disabled"] == 1
    data["users"][0]["enabled"] = True
    data["observed_at"] = "2026-03-01T10:00:00Z"
    assert security.post(url, json=data).is_success
    login("first", None, True)


def test_explicit_groups_only_narrow_permissions(monkeypatch):
    monkeypatch.setenv("EZ_OIDC_ROLE_GROUPS", '{"analyst":["/Architecture"]}')
    rules = identity.group_policy()
    assert identity.matches_groups(rules, "analyst", {"groups": ["/Architecture"]})
    for claims in [
        {},
        {"groups": "/Architecture"},
        {"groups": []},
        {"groups": ["/Architecture/East"]},
        {"groups": [None, "/Architecture"]},
    ]:
        assert not identity.matches_groups(rules, "analyst", claims)
    assert not identity.matches_groups(rules, "security", {"groups": ["/Architecture"]})
    for value in ["{}", "null", '{"analyst":"HR"}', '{"root":["/Architecture"]}']:
        monkeypatch.setenv("EZ_OIDC_ROLE_GROUPS", value)
        with pytest.raises(RuntimeError):
            identity.group_policy()


def test_existing_session_cannot_cross_group_policy(login, monkeypatch):
    client = login("group-bound", "analyst")
    actor = client.get("/auth/session").json()["actor"]
    assert client.get("/api/v1/state").is_success
    monkeypatch.setenv("EZ_OIDC_ROLE_GROUPS", '{"analyst":["/Architecture"]}')
    assert client.get("/auth/session").status_code == 401
    with pytest.raises(identity.HTTPException) as rejected:
        identity.worker_actor(actor)
    assert rejected.value.status_code == 403


@pytest.mark.parametrize("initial", ["", '{"analyst":["/Architecture"]}'])
def test_policy_round_trip_never_reactivates_session(login, monkeypatch, initial):
    # The login fixture signs a real test ID token, with a matching group.
    policy = '{"analyst":["/Architecture"]}'
    monkeypatch.setenv("EZ_OIDC_ROLE_GROUPS", initial)
    client = login("policy-cycle", "analyst")
    assert client.get("/auth/session").is_success
    monkeypatch.setenv("EZ_OIDC_ROLE_GROUPS", "" if initial else policy)
    identity.check_restored()
    assert client.get("/auth/session").status_code == 401
    monkeypatch.setenv("EZ_OIDC_ROLE_GROUPS", initial)
    identity.check_restored()
    assert client.get("/auth/session").status_code == 401
