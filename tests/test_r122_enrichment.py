"""Measure current observed candidates, never infer field contracts from metrics."""

import base64
import csv
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from test_core import client, post, publish

from apps.api.worker import work


def read(path):
    response = client.get("/api/v1/" + path, headers={"X-Demo": "analyst"})
    assert response.is_success, response.text
    return response.json()


def upload(kind, name, env, observed, document):
    body = {
        "name": name,
        "kind": kind,
        "environment": env,
        "observed_at": observed.isoformat(),
        "content": base64.b64encode(json.dumps(document).encode()).decode(),
    }
    preview = post("feed-files", data=body)
    assert preview.is_success, preview.text
    body["expected"] = preview.json()["fingerprint"]
    first = post("feed-files", data=body)
    assert first.is_success, first.text
    second = post("feed-files", data=body)
    assert second.is_success and second.json()["repeated"]
    assert second.json()["created"] == 0
    assert second.json()["snapshot"] == first.json()["snapshot"]


def signals(name, env, observed, pairs):
    rows = [
        {
            "metric": {"sender": a, "receiver": b, "environment": env, "status": "ok"},
            "value": [int(observed.timestamp()), "19"],
        }
        for a, b in pairs
    ]
    upload(
        "prometheus",
        name,
        env,
        observed,
        {"status": "success", "data": {"resultType": "vector", "result": rows}},
    )


def current(rows, as_of):
    # Evaluation rule. Unverified parties, old samples and descriptions are
    # separate gaps. Multiple sources can support the same directed relation.
    found = set()
    for row in rows:
        participants = row["evidence"].get("participants")
        if not participants or not all(
            p["reason"] in ("ID", "алиас") for p in participants
        ):
            continue
        if as_of - datetime.fromisoformat(row["observed"]) > timedelta(days=1):
            continue
        found.add((row["environment"], *(p["id"] for p in participants)))
    return found


def test_separate_inventory_and_enrichment():
    assert post(
        "setup", data={"name": "Проверка наблюдений", "domain": "Учёт"}
    ).is_success
    job = post(
        "imports",
        data={"files": {"systems.csv": Path("fixtures/systems.csv").read_text()}},
    ).json()["id"]
    assert work()
    revision = post(f"imports/{job}/apply?base=0", data=list(range(6))).json()["id"]
    assert publish(revision) == 200
    now = datetime.now(UTC).replace(microsecond=0)
    prior = now - timedelta(minutes=10)
    signals(
        "edge",
        "PROD",
        prior,
        [
            ("CPQ", "ESB"),
            ("ERP", "ESB"),
            ("CRM", "Offer-Service"),
        ],
    )
    signals("edge", "TEST", prior, [("ERP", "ESB"), ("CRM", "Offer-Service")])
    signals("warehouse", "PROD", now - timedelta(days=4), [("WMS", "ERP")])
    upload(
        "openapi",
        "price",
        "PROD",
        prior,
        json.loads(Path("fixtures/feeds/openapi.json").read_text()),
    )
    before = read("review")["rows"]
    assert read("state")["org"]["rev"] == 1
    assert any(r["source"].endswith("/file:price") for r in before)
    assert len(current(before, now)) == 3
    missing = next(
        r
        for r in before
        if r["environment"] == "PROD"
        and r["evidence"].get("participants", [{}, {}])[1].get("id") == "Offer-Service"
    )
    change = post(
        f"review/{missing['id']}?action=draft&participant=receiver&target=CPQ"
    )
    assert change.is_success, change.text
    assert not read("review")["aliases"]
    assert publish(change.json()) == 200
    for env in ["PROD", "TEST"]:
        signals("edge", env, now, [("CRM", "Offer-Service")])
    signals("warehouse", "PROD", now, [("WMS", "ERP")])
    signals(
        "other",
        "PROD",
        now,
        [
            ("CRM", "Offer-Service"),
            ("ESB", "CPQ"),
            ("ERP", "ESB"),
        ],
    )
    otel = json.loads(Path("fixtures/feeds/otel.json").read_text())
    for resource in otel["resourceSpans"]:
        for scope in resource["scopeSpans"]:
            for span in scope["spans"]:
                span["endTimeUnixNano"] = str(int(now.timestamp()) * 10**9)
                span["startTimeUnixNano"] = str((int(now.timestamp()) - 1) * 10**9)
    upload("otel", "traces", "PROD", now, otel)
    after = read("review")["rows"]
    aliases = [
        r
        for r in after
        if any(p["reason"] == "алиас" for p in r["evidence"].get("participants", []))
    ]
    assert len(aliases) == 1
    row = aliases[0]
    assert row["source"] == "calls/file:edge" and row["environment"] == "PROD"
    path = f"peer-reviews/{row['id']}"
    assert post(path + "/request?recipient=receiver").is_success
    assert post(
        path + "/answer",
        "receiver",
        {"decision": "confirm", "note": "Проверено получателем"},
    ).is_success
    state = read("state")
    assert state["org"]["rev"] == 2  # systems and alias only
    assert not state["flows"] and not state["fields"] and not state["mapping"]
    # Open the oracle after the application has processed all evidence.
    with Path("fixtures/flows.csv").open(encoding="utf-8-sig") as file:
        truth = {
            (f["environment"], f["sender"], f["receiver"]) for f in csv.DictReader(file)
        }
    truth.add(("TEST", "ERP", "ESB"))
    assert len(truth) == 8
    for rows, expected in [(before, (3, 0, 5)), (after, (7, 0, 1))]:
        found = current(rows, now)
        assert (len(found & truth), len(found - truth), len(truth - found)) == expected
    assert truth - current(after, now) == {("PROD", "MDM", "ESB")}
