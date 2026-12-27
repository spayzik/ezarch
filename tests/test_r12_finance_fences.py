"""Defensive regressions for authorized finance operations and coherent reads."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi import Request
from psycopg.errors import LockNotAvailable
from test_core import client
from test_portfolio_registry import proposal
from test_portfolio_safety import expense, setup_catalog

from apps.api import identity, licenses, portfolio
from apps.api.core import tx
from apps.api.main import app

ISSUER = "https://finance-test.example"


@pytest.mark.parametrize("changed", ["role", "scope"])
def test_finance_mutation_rechecks_authorization_after_authentication(
    monkeypatch, changed
):
    setup_catalog()
    monkeypatch.setenv("OIDC_ISSUER", ISSUER)
    with tx() as c:
        finance = c.execute(
            "insert into principals(issuer,subject,role) values(%s,'finance-synthetic','finance') returning id",
            (ISSUER,),
        ).fetchone()["id"]
        security = c.execute(
            "insert into principals(issuer,subject,role) values(%s,'security-synthetic','security') returning id",
            (ISSUER,),
        ).fetchone()["id"]
    authenticated = Event()
    changed_by_security = Event()

    def before_business_handler(request: Request):
        if request.headers.get("X-Demo") == "security":
            return identity.Principal("security", security)
        with tx() as c:
            row = c.execute(
                "select role from principals where id=%s and issuer=%s and enabled",
                (finance, ISSUER),
            ).fetchone()
        assert row["role"] == "finance"
        authenticated.set()
        assert changed_by_security.wait(20)
        return identity.Principal(row["role"], finance)

    monkeypatch.setitem(
        app.dependency_overrides, identity.role, before_business_handler
    )
    security_header = {"X-Demo": "security"}
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = (
            pool.submit(expense, reference="STALE-AUTH", contract="CRM-24")
            if changed == "scope"
            else pool.submit(proposal, source="STALE-AUTH")
        )
        try:
            assert authenticated.wait(15)
            if changed == "scope":
                result = client.put(
                    "/api/v1/finance/scope",
                    headers=security_header,
                    json={"actor": str(finance), "domains": []},
                )
            else:
                principals = client.get(
                    "/api/v1/access/principals", headers=security_header
                )
                principals.raise_for_status()
                previous = next(
                    row
                    for row in principals.json()["rows"]
                    if row["id"] == str(finance)
                )
                result = client.put(
                    f"/api/v1/access/principals/{finance}",
                    headers=security_header,
                    json={
                        "expected": previous["version"],
                        "action": "reader",
                        "reason": "Стенд",
                    },
                )
            result.raise_for_status()
        finally:
            changed_by_security.set()
        result = future.result(timeout=20)
    assert result.status_code == 403
    with tx() as c:
        assert not c.execute(
            "select 1 from expenses where reference='STALE-AUTH'"
        ).fetchone()
        assert not c.execute(
            "select 1 from initiatives where source='STALE-AUTH'"
        ).fetchone()


@pytest.mark.parametrize(
    "route,module,name",
    [
        ("portfolio", portfolio, "report"),
        ("portfolio/export?format=csv", portfolio, "report"),
        ("portfolio/export?format=xlsx", portfolio, "report"),
        ("licenses", licenses, "contracts"),
    ],
)
def test_finance_read_endpoints_hold_one_consistent_clock_snapshot(
    monkeypatch, route, module, name
):
    setup_catalog()
    original = getattr(module, name)
    checked = []

    def competing_writer_is_fenced(*args, **kwargs):
        with pytest.raises(LockNotAvailable), tx() as competitor:
            competitor.execute("select version from finance_clock for update nowait")
        checked.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(module, name, competing_writer_is_fenced)
    response = client.get("/api/v1/" + route, headers={"X-Demo": "director"})
    assert response.is_success and checked == [True]


def test_authorized_write_fences_principal_and_missing_scope_until_commit(monkeypatch):
    from apps.api.initiatives import global_finance

    monkeypatch.setenv("OIDC_ISSUER", ISSUER)
    with tx() as c:
        finance = c.execute(
            "insert into principals(issuer,subject,role) values(%s,'finance-synthetic','finance') returning id",
            (ISSUER,),
        ).fetchone()["id"]
    actor = identity.Principal("finance", finance)
    with tx() as writing:
        global_finance(writing, actor)
        assert not writing.execute(
            "select actor from finance_scopes where actor=%s", (str(finance),)
        ).fetchone()
        with pytest.raises(LockNotAvailable), tx() as revoke:
            revoke.execute("set local lock_timeout='200ms'")
            revoke.execute(
                "update principals set enabled=false where id=%s", (finance,)
            )
        with tx() as scope_change:
            guard = scope_change.execute(
                """select pg_try_advisory_xact_lock(
                    hashtextextended('ezarch-finance-scope-'||%s,0)) acquired""",
                (str(finance),),
            ).fetchone()
            assert not guard["acquired"]
    with tx() as revoke:
        revoke.execute("update principals set enabled=false where id=%s", (finance,))
        assert not revoke.execute(
            "select enabled from principals where id=%s", (finance,)
        ).fetchone()["enabled"]
