from datetime import UTC, datetime, timedelta

from test_core import client, post, publish, seed, tx
from test_r122_enrichment import read, signals, upload


def page(env="PROD", state="all", **params):
    response = client.get(
        "/api/v1/review/relations",
        params={"environment": env, "state": state, **params},
        headers={"X-Demo": "analyst"},
    )
    assert response.is_success
    return response.json()


def test_enrichment_never_publishes_or_infers_use_from_a_schema():
    with tx() as c:
        seed(c)
    now = datetime.now(UTC).replace(microsecond=0)
    original = read("state")
    for role in ["reader", "director", "auditor", "sales_reader", "finance"]:
        assert (
            client.get(
                "/api/v1/review/relations?environment=PROD", headers={"X-Demo": role}
            ).status_code
            == 403
        )
    assert page(state="missing")["rows"]
    assert page(limit=1)["more"]
    assert (
        page(limit=1)["rows"] + page(offset=1, limit=1)["rows"] == page(limit=2)["rows"]
    )
    specification = {
        "openapi": "3.1.0",
        "info": {"title": "Trial", "version": "1"},
        "paths": {
            "/quote": {
                "get": {
                    "responses": {"200": {"description": "OK"}},
                    "x-sender": "ESB",
                    "x-receiver": "CPQ",
                }
            }
        },
    }
    upload("openapi", "declaration", "PROD", now, specification)
    assert page(state="declared")["rows"][0]["receiver"] == "CPQ"
    assert not page(state="observed")["rows"]
    signals("edge", "PROD", now - timedelta(days=3), [("WMS", "ERP")])
    assert page(state="stale")["rows"][0]["age_hours"] >= 72
    signals(
        "edge",
        "PROD",
        now,
        [("WMS", "ERP"), ("ESB", "CPQ"), ("CRM", "X-test"), ("WMS", "WMS")],
    )
    assert not page(state="stale")["rows"]
    assert not page(state="declared")["rows"]
    assert {(x["sender"], x["receiver"]) for x in page(state="observed")["rows"]} == {
        ("WMS", "ERP"),
        ("ESB", "CPQ"),
    }
    assert not page("TEST", "observed")["rows"]
    unresolved = page(state="unresolved")["rows"]
    assert len(unresolved) == 2
    proposal = next(x for x in unresolved if x["receiver"] == "X-test")["proposal"]
    assert read("state")["org"] == original["org"]
    signals("different", "PROD", now, [("CRM", "X-test")])
    result = post(f"review/{proposal}?action=draft&participant=receiver&target=CPQ")
    assert result.is_success
    assert len(page(state="unresolved")["rows"]) == 3
    assert publish(result.json()) == 200
    assert len(page(state="unresolved")["rows"]) == 2
    rows = page(state="observed")["rows"]
    assert any(
        r["sender"] == "CRM"
        and r["receiver"] == "CPQ"
        and r["source"] == "calls/file:edge"
        for r in rows
    )
    after = read("state")
    for key in ["systems", "flows", "fields", "mapping"]:
        assert after[key] == original[key]
