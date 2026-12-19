"""Control cases for R10.1. All network responses and identifiers are synthetic."""

from datetime import UTC, datetime, timedelta
import json

import httpx
import pytest
from test_core import client, post, publish

from apps.api import feeds, worker
from apps.api.core import tx


def get(path, role="analyst"):
    r = client.get("/api/v1/" + path, headers={"X-Demo": role})
    assert r.is_success, r.text
    return r.json()


@pytest.fixture
def feed(monkeypatch):
    assert post(
        "setup", data={"name": "Control", "domain": "D", "demo": True}
    ).is_success
    item = dict(
        kind="calls",
        name="demo",
        environment="PROD",
        url="https://example.invalid/demo",
        seconds=600,
    )
    monkeypatch.setenv("EZ_FEEDS", json.dumps([item]))
    return item


def sample(**changes):
    return dict(
        dict(
            source="demo",
            observed_at=datetime.now(UTC).isoformat(),
            complete=True,
            environment="PROD",
            calls=[dict(id="step-1", sender="ESB", receiver="ERP", count=2)],
        ),
        **changes,
    )


def test_one_bad_config_does_not_disable_others(feed, monkeypatch):
    monkeypatch.setenv(
        "EZ_FEEDS",
        json.dumps(
            [
                feed,
                dict(
                    feed, name="broken", url="https://user:DO-NOT-LOG@example.invalid"
                ),
            ]
        ),
    )
    items = get("feeds")
    assert [x["name"] for x in items] == ["demo"] and "DO-NOT-LOG" not in str(items)
    monkeypatch.setenv(
        "EZ_FEEDS",
        json.dumps([feed, dict(feed, url="https://example.invalid/duplicate")]),
    )
    assert feeds.feeds() == []


def test_check_does_not_defer_due_poll(feed, monkeypatch):
    monkeypatch.setattr(feeds, "fetch", lambda _: sample())
    assert post("feeds/demo?check=true").is_success and worker.work()
    assert get("feeds")[0]["success"] is None
    assert not get("review")["rows"]
    feeds.tick()
    assert worker.work()
    assert len(get("review")["rows"]) == 1
    assert post("feeds/demo?check=true").is_success and worker.work()
    feeds.tick()
    assert not worker.work()


def test_stale_poll_does_not_overwrite_newer_manual_data(feed, monkeypatch):
    newer = sample()
    older = sample(observed_at=(datetime.now(UTC) - timedelta(days=1)).isoformat())
    with tx() as c:
        feeds.sync(c, "calls", newer)
    monkeypatch.setattr(feeds, "fetch", lambda _: older)
    feeds.tick()
    assert worker.work()
    status = get("feeds")[0]
    assert status["success"] is None and status["history"][0]["status"] == "failed"


def test_invalid_lease_rolls_back_observation(feed, monkeypatch):
    monkeypatch.setattr(feeds, "fetch", lambda _: sample())
    real_sync = feeds.sync

    def expire(c, *args, **kwargs):
        n = real_sync(c, *args, **kwargs)
        c.execute("update jobs set lease=now()-interval '1 second'")
        return n

    monkeypatch.setattr(feeds, "sync", expire)
    feeds.tick()
    assert worker.work()
    assert not get("review")["rows"]
    with tx() as c:
        assert not c.execute("select 1 from call_samples").fetchone()


def test_no_credential_material_from_http_failure(feed, monkeypatch):
    def fail(_):
        request = httpx.Request("GET", "https://example.invalid/private")
        raise httpx.HTTPStatusError(
            "DO-NOT-LOG",
            request=request,
            response=httpx.Response(
                429, request=request, headers={"Retry-After": "60"}
            ),
        )

    monkeypatch.setattr(feeds, "fetch", fail)
    feeds.tick()
    assert worker.work()
    row = get("feeds")[0]["history"][0]
    assert row["status"] == "retry" and "DO-NOT-LOG" not in str(row)
    with tx() as c:
        assert c.execute(
            "select available>=now()+interval '55 seconds' ok from jobs"
        ).fetchone()["ok"]


def test_ambiguous_owner_and_repeated_observation(feed):
    form = dict(
        source="survey-a",
        external_id="ERP",
        name="ERP",
        owner="other",
        purpose="test",
        peer="ESB",
        domain="D",
        observed_at="2026-01-01T10:00:00Z",
    )
    assert post("sources/survey", data=form).json() == 1
    assert (
        post(
            "sources/survey", data=dict(form, observed_at="2026-01-02T10:00:00Z")
        ).json()
        == 0
    )
    assert (
        post("sources/survey", data=dict(form, source="survey-b", owner="third")).json()
        == 1
    )
    row = get("review")["rows"][0]
    assert row["owner_conflict"] and row["published"]["owner_group"] == "erp"
    assert {x["owner"] for x in row["claims"]} == {"other", "third"}
    assert post(f"review/{row['id']}?action=draft").status_code == 409
    assert get("systems/ERP")["data"]["owner_group"] == "erp"


def test_unresolved_call_alias_requires_publication(feed, monkeypatch):
    data = sample(calls=[dict(id="a4", sender="ESB", receiver="DealSystem", count=42)])
    monkeypatch.setattr(feeds, "fetch", lambda _: data)
    feeds.tick()
    assert worker.work()
    row = get("review")["rows"][0]
    assert row["evidence"]["participants"][1]["reason"] == "требуется проверка"
    path = f"review/{row['id']}?action=draft&participant=receiver&target=CPQ"
    assert post(path, "reader").status_code == 403
    result = post(path)
    assert result.is_success, result.text
    assert not get("review")["aliases"]
    assert publish(result.json()) == 200
    assert post("feeds/demo").is_success and worker.work()
    rows = get("review")["rows"]
    assert len(rows) == 2 and rows[-1]["evidence"]["participants"][1]["id"] == "CPQ"
    assert len(get("flows")) == 7
    assert post("feeds/demo").is_success and worker.work()
    assert len(get("review")["rows"]) == 2


def test_strip_messages_and_transport_secrets(feed):
    doc = {
        "source": "gateway",
        "environment": "PROD",
        "routes": [
            {
                "flow": "missing",
                "sender": "ERP",
                "receiver_alias": "ESB",
                "headers": {"Authorization": "DO-NOT-LOG"},
                "body": "DO-NOT-LOG",
            }
        ],
    }
    assert post("sources/routes", data=doc).json() == 1
    spec = {
        "source": "demo",
        "paths": {
            "/sample": {
                "post": {
                    "parameters": [
                        {
                            "in": "header",
                            "name": "Authorization",
                            "example": "DO-NOT-LOG",
                        }
                    ],
                    "description": "DO-NOT-LOG",
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "Price": {
                                                "type": "string",
                                                "example": "DO-NOT-LOG",
                                            }
                                        },
                                    }
                                }
                            }
                        }
                    },
                }
            }
        },
    }
    assert post("sources/openapi", data=spec).json() == 1
    assert "DO-NOT-LOG" not in str(get("review"))
    assert "Price" in str(get("review"))


def test_survey_without_peer_does_not_invent_flow(feed):
    form = dict(
        source="owner",
        external_id="ERP",
        name="ERP",
        owner="other",
        purpose="test",
        domain="D",
    )
    assert post("sources/survey", data=form).json() == 1
    assert post("sources/survey", data=dict(form, peer="  ")).json() == 0
    assert (
        post("sources/survey", data=dict(form, source="owner-123")).status_code == 403
    )
    row = get("review")["rows"][0]
    assert row["evidence"]["fact"] == "Получатель не установлен"
    assert not get("peer-reviews")["paths"]
    assert (
        post(f"peer-reviews/{row['id']}/request?recipient=receiver").status_code == 404
    )
    assert post(f"review/{row['id']}?action=owner").status_code == 422
    before = get("systems/ERP")["data"]
    result = post(f"review/{row['id']}?action=owner", data={"note": "Сверено"})
    assert result.is_success, result.text
    assert before == get("systems/ERP")["data"]
    assert publish(result.json()) == 200
    assert {**before, "owner_group": "other"} == get("systems/ERP")["data"]
    assert len(get("flows")) == 7


def test_alias_must_resolve_before_route_can_supply_fields(feed):
    data = {
        "source": "esb",
        "environment": "PROD",
        "routes": [
            {
                "flow": "F-A4",
                "sender": "ESB",
                "receiver_alias": "not-cpq",
                "response": {
                    "schema": [
                        {
                            "name": "foreign",
                            "type": "Date",
                            "required": False,
                            "nullable": False,
                        }
                    ]
                },
            }
        ],
    }
    assert post("sources/routes", data=data).json() == 1
    row = get("review")["rows"][0]
    assert "new" not in row["evidence"]
    match = f"review/{row['id']}/match?flow=F-A4"
    assert post(match, "architect").status_code == 422
    alias = post(f"review/{row['id']}?action=draft&target=CPQ")
    assert alias.is_success and publish(alias.json()) == 200
    assert post("sources/routes", data=data).json() == 1
    updated = get("review")["rows"][-1]
    assert updated["evidence"]["confirmed_receiver"] == "CPQ"
    assert post(f"review/{updated['id']}/match?flow=F-A4", "architect").json() == {
        "created": 1
    }
    assert get("review")["rows"][-1]["evidence"]["new"]["name"] == "foreign"
    assert post("sources/routes", data=data).json() == 0
    data["environment"] = "TEST"
    assert post("sources/routes", data=data).json() == 1
    assert "new" not in get("review")["rows"][-1]["evidence"]
