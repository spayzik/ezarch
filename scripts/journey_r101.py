"""One real API, worker, two local read-only services. No seed or business SQL."""

import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager, ExitStack
from datetime import datetime, UTC
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlparse, parse_qs

import httpx

if (
    os.getenv("EZ_DEMO") != "1"
    or not os.getenv("DB_NAME", "").startswith("ezarch_journey_")
    or os.getenv("DB_HOST", "127.0.0.1") != "127.0.0.1"
):
    raise RuntimeError("Only a new local synthetic ezarch_journey_* database")
from apps.api.core import tx

with tx() as c:
    if c.execute("select 1 from org").fetchone():
        raise RuntimeError("Use a fresh database")
    for name in ("systems", "flows", "licenses", "people", "sources", "jobs"):
        assert not c.execute(f"select 1 from {name}").fetchone()


def now():
    return datetime.now(UTC).isoformat()


def fixture(name):
    return Path("fixtures", name).read_text(encoding="utf-8-sig")


def attribute(k, v):
    return {"key": k, "value": {"stringValue": v}}


def observation(i, src, dst):
    finish = stamp - i * 10**9
    return {
        "resource": {
            "attributes": [
                attribute("service.name", src),
                attribute("deployment.environment.name", "PROD"),
            ]
        },
        "scopeSpans": [
            {
                "spans": [
                    {
                        "kind": 3,
                        "traceId": f"{i:032x}",
                        "spanId": f"{i:016x}",
                        "startTimeUnixNano": str(finish - 500000),
                        "endTimeUnixNano": str(finish),
                        "attributes": [attribute("peer.service", dst)],
                        "status": {"code": 1},
                    }
                ]
            }
        ],
    }


stamp = time.time_ns()
examples = [("ESB", "CPQ"), ("ERP-01", "ESB"), ("ESB", "UNKNOWN")]
messages = {
    "otel": {
        "resourceSpans": [observation(i, *pair) for i, pair in enumerate(examples, 1)]
    },
    "routes": {
        "observed_at": now(),
        "environment": "PROD",
        "complete": True,
        "routes": [
            {
                "flow": "F-A3",
                "sender": "ERP",
                "receiver": "ESB",
                "response": {"schema": []},
            }
        ],
    },
}
requests = {"otel": 0, "routes": 0}


@contextmanager
def export_service(kind):
    class Source(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/" + kind:
                self.send_error(404)
                return
            requests[kind] += 1
            content = json.dumps(messages[kind]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Source) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/{kind}"
        finally:
            server.shutdown()


@contextmanager
def application():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        fd = sock.fileno()
        api = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "apps.api.main:app",
                "--fd",
                str(fd),
                "--log-level",
                "warning",
                "--no-access-log",
            ],
            pass_fds=(fd,),
        )
        worker = subprocess.Popen([sys.executable, "-m", "apps.api.worker"])
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{sock.getsockname()[1]}/api/v1/",
                timeout=30,
                trust_env=False,
            ) as client:
                client.get("ready").raise_for_status()
                yield client
        finally:
            for proc in (worker, api):
                proc.terminate()
                proc.wait(timeout=12)


def call(path, role="analyst", body=None, expected=200, key=None):
    headers = {"X-Demo": role}
    if key:
        headers["Idempotency-Key"] = key
    r = client.request(
        "GET" if body is None else "POST", path, headers=headers, json=body
    )
    if r.status_code != expected:
        raise AssertionError((path, role, r.status_code, r.json().get("detail")))
    return r.json()


def poll(read):
    for _ in range(150):
        value = read()
        if value is not None:
            return value
        time.sleep(0.2)
    raise TimeoutError("Worker did not finish")


def finish(job, role="analyst"):
    result = poll(lambda: call("jobs/" + str(job), role).get("result"))
    assert not result.get("error"), result.get("error")
    return result


def publish(change):
    for action, role in (
        ("submit", "analyst"),
        ("review", "sender"),
        ("review", "receiver"),
        ("publish", "architect"),
    ):
        response = call(f"changes/{change}/{action}", role, {})
    assert response["status"] == "published"


def revision():
    return call("state")["org"]["rev"]


def inventory(files, count):
    job = call("imports", body={"files": files})["id"]
    result = finish(job)
    assert not result["errors"] and len(result["items"]) == count, (
        result["errors"][:1],
        len(result["items"]),
    )
    if count:
        change = call(
            f"imports/{job}/apply?base=" + str(result["base"]),
            body=list(range(count)),
            key=f"apply-{job}",
        )
        publish(change["id"])


def wait_feed(name, id=None):
    def read():
        feed = next(x for x in call("feeds") if x["name"] == name)
        row = next((x for x in feed["history"] if id is None or x["id"] == id), None)
        if not row or row["status"] in ("running", "queued", "retry"):
            return None
        assert row["status"] == "done", row["result"].get("error")
        return row["result"]

    return poll(read)


def run_feed(name):
    return wait_feed(name, call(f"feeds/{name}", body={})["id"])


def proposals():
    return call("review")["rows"]


def assistant(role, query, tool):
    return finish(call("assistant", role, {"query": query, "tool": tool})["id"], role)


def counts():
    return {
        k: call("catalog/" + k)["total"] for k in ("systems", "flows", "fields")
    } | {
        "revision": revision(),
        "proposals": len(proposals()),
        "agreements": len(call("licenses", "director")),
    }


def record(stage, **proof):
    evidence.append({"stage": stage, "result": "PASS", **proof})
    print(stage, "PASS", flush=True)


evidence = []
with ExitStack() as stack:
    feeds = [
        dict(
            kind=k,
            name=k,
            seconds=3600,
            mode="test-http",
            environment="PROD",
            paused=True,
            url=stack.enter_context(export_service(k)),
        )
        for k in messages
    ]
    os.environ.update(
        EZ_FEEDS=json.dumps(feeds),
        GRAFANA_URL="http://127.0.0.1:3000",
        PROMETHEUS_URL="",
        LLM_URL="",
        LLM_MODEL="",
    )
    with application() as client:
        call("setup", body={"name": "Стенд без начальных данных", "domain": "Учёт"})
        assert revision() == 0 and call("onboarding")["summary"]["systems"] == 0
        systems = {"systems.csv": fixture("systems.csv")}
        inventory(systems, 6)
        directory = json.loads(fixture("directory/ad.json"))
        call("sources/directory", "security", directory)
        assert call("directory", "security")[0]["accounts"] == 3
        lines = fixture("flows.csv").splitlines()
        flows = {"flows.csv": "\n".join(x for x in lines if not x.startswith("F-A4,"))}
        inventory(flows, 6)
        record("empty-import", systems=6, accounts=3, revision=revision())
        for feed in feeds:
            call(
                "feeds/" + feed["name"] + "/settings",
                "architect",
                {"paused": False, "seconds": 3600},
            )
        for name in messages:
            wait_feed(name)
        assert all(requests.values()) and len(proposals()) == 3
        record("scheduler", formats=["OTLP JSON", "ESB routes"], polls=dict(requests))
        for owner in ("supply", "erp"):
            body = dict(
                name="1С ERP",
                domain="Учёт",
                purpose="Цены",
                owner=owner,
                external_id="ERP",
                source="team-" + owner,
            )
            call("sources/survey", body=body)
        claims = [x for x in proposals() if x["evidence"].get("survey")]
        assert len(claims) == 2 and all(x["owner_conflict"] for x in claims)
        call(
            f"review/{claims[0]['id']}?action=owner",
            body={"note": "Проверка"},
            expected=409,
        )
        for x in claims:
            call(
                f"review/{x['id']}?action=reject",
                body={"note": "Сохранить опубликованную команду erp"},
            )
        calls = [r for r in proposals() if r["source"] == "calls/otel"]

        def endpoints(row):
            return [e["id"] for e in row["evidence"]["participants"]]

        alias = next(r for r in calls if endpoints(r)[0] == "ERP-01")
        publish(
            call(
                f"review/{alias['id']}?action=draft&participant=sender&target=ERP",
                body={},
            )
        )
        assert run_feed("otel")["created"] == 1
        resolved = {
            tuple(endpoints(r))
            for r in proposals()
            if r["source"] == "calls/otel"
            and all(
                e["reason"] in ("ID", "алиас") for e in r["evidence"]["participants"]
            )
        }
        expected = {("ESB", "CPQ"), ("ERP", "ESB")}
        assert resolved == expected
        unresolved = sum(any(x == "UNKNOWN" for x in pair) for pair in examples)
        conflicts = sum(x.get("conflicting_claims", False) for x in proposals())
        assert not conflicts and unresolved == 1
        owners = sum(
            bool(s.get("owner_group")) for s in call("catalog/systems")["rows"]
        )
        assert owners == 6
        record(
            "identity",
            precision=[len(expected & resolved), len(resolved)],
            recall=[len(expected & resolved), len(expected)],
            false_matches=[len(resolved - expected), len(resolved)],
            unresolved=[unresolved, len(examples)],
            owner_conflicts_after=[conflicts, 1],
            owners=[owners, 6],
        )
        target = next(r for r in calls if endpoints(r) == ["ESB", "CPQ"])
        url = f"peer-reviews/{target['id']}"
        call(url + "/request?recipient=receiver", body={})
        call(
            url + "/answer",
            "receiver",
            dict(decision="confirm", note="Контрольный ответ получен"),
        )
        flow = dict(
            external_id="F-A4",
            interaction_id="INT-142",
            interaction_name="Запрос закупочной цены",
            local_code="A4",
            label="Ответ в DealSystem",
            role="response",
            reply_to="F-A1",
            transport="HTTP",
            format="JSON",
            owner_group="bus",
        )
        publish(call(url + "/draft", body=flow)["id"])
        fields = {k: fixture(k) for k in ("fields.csv", "mapping.csv")}
        inventory(fields, 15)
        steps = call("graph/route?flow=F-A4")["flows"]
        assert [x["local_code"] for x in steps] == ["A1", "A2", "A3", "A4"]
        assert (
            call("lineage?fieldId=FLD-31&direction=downstream")["paths"][0]["steps"][0][
                "target"
            ]["path"]
            == "purchasePrice"
        )
        messages["routes"].update(
            routes=json.loads(fixture("routes.json"))["routes"][:1], observed_at=now()
        )
        assert run_feed("routes")["created"] == 1
        addition = next(x for x in proposals() if x["evidence"].get("new"))
        assert addition["evidence"]["new"]["name"] == "validUntil"
        change = call(
            f"review/{addition['id']}?action=draft&master=ERP&version=2.2", body={}
        )
        assert len(call("contracts?flow=F-A4")[0]["fields"]) == 3
        record(
            "A4-contract",
            path=["Price", "purchasePrice"],
            unpublished_change=change,
            revision=revision(),
        )
        for env in ["PROD", "TEST"]:
            for system in ("ESB", "CPQ", "CRM"):
                identifier = system.lower() + "-01"
                call(
                    "health/instances",
                    "ops",
                    dict(
                        id=identifier,
                        system=system,
                        environment=env,
                        metric_label=identifier,
                        ttl=180,
                        dashboard="demo",
                    ),
                )
        for provider, consumer, flow_id, process in (
            ("esb-01", "cpq-01", "F-A4", "Расчёт предложения"),
            ("cpq-01", "crm-01", "F-B1", "Продажи"),
        ):
            call(
                "operations/dependencies",
                "architect",
                dict(
                    environment="PROD",
                    provider=provider,
                    consumer=consumer,
                    service="Цена",
                    process=process,
                    flow=flow_id,
                    evidence="SYN-SLA",
                    fallback="Ручная проверка",
                ),
            )
        for env, up in [("PROD", 0), ("TEST", 1)]:
            logged = call(
                "health/events",
                "ops",
                dict(
                    instance="esb-01",
                    environment=env,
                    occurred=now(),
                    fact="Контроль доступности",
                    classification="Факт",
                    source="SYN-CHECK",
                    up=up,
                    flows=["F-A4"] if not up else [],
                ),
            )
            read = call(
                "health/instances?environment="
                + env
                + "&event_id="
                + str(logged["id"]),
                "ops",
            )
            instance = read["instances"][0]
            assert instance["availability"] == ("Доступен" if up else "Отказ")
            assert "from" in parse_qs(urlparse(instance["grafana"]).query)
            paths = call("operations/impact?instance=esb-01&environment=" + env, "ops")[
                "paths"
            ]
            assert len(paths) == (0 if up else 2)
            if not up:
                assert paths[0]["team"] == "cpq" and len(paths[1]["steps"]) == 2
                incident = logged["id"]
        impact = call(
            "impact/field",
            "architect",
            dict(field="FLD-31", revision=revision(), target_type="String"),
        )
        assert impact["before"]["type"] == "Decimal(18,2)"
        step = impact["paths"][0]["steps"][0]
        assert (
            step["processes"][0]["process"] == "Расчёт предложения"
            and step["consumer"] == "CPQ"
        )
        record(
            "field-impact",
            owner=step["owner"],
            process=step["processes"][0]["process"],
            consumer=step["consumer"],
        )
        record(
            "ESB", PROD="down", TEST="up", event=incident, owner="cpq", dependencies=2
        )
        ledger = dict(
            kind="plan",
            period=2026,
            filename="registry.csv",
            content=systems["systems.csv"],
        )
        check = call("costs/import", "finance", ledger)
        call("costs/import", "finance", dict(ledger, expected=check["checksum"]))
        for system in ("CRM", "CPQ"):
            call(
                "capabilities", "finance", dict(system=system, capability="Предложение")
            )
        terms = dict(
            system="CRM",
            contract="PILOT-01",
            publisher="Demo",
            metric="named",
            can_reduce=True,
            permission_source="SYN-01",
            min_seats=400,
            reserved_seats=0,
            paid_seats=500,
            active_unique_90d=310,
            annual_unit_price_rub="16000",
            coverage="complete",
            as_of="2026-12-01",
            review_by="2027-01-15",
            renewal="2027-02-15",
            notice_days=30,
            included_in_plan=True,
        )
        call("licenses", "finance", terms)
        portfolio = call("portfolio", "director")
        assert (
            float(portfolio["exact_potential"]) == 1600000
            and float(portfolio["exact_confirmed"]) == 0
        )
        for source in ("seats", "consolidation"):
            call(
                "initiatives",
                "finance",
                dict(
                    source=source,
                    system="CRM",
                    period=2026,
                    owner="sales",
                    due="2027-01-01",
                    amount="1600000",
                    contract="PILOT-01",
                    evidence="SYN-" + source,
                ),
            )
        assert all(x["conflict"] for x in call("initiatives", "director"))
        rev = revision()
        preview = f"impact/preview?system=CRM&replacement=CPQ&revision={rev}"
        model = dict(
            period=2026,
            migration="1500000",
            retirement="500000",
            extra_annual="250000",
            rationale="Сверить потоки",
        )
        full = call(preview, "director", model)
        partial = call(
            preview, "director", dict(model, retained="2500000", transfer=["F-B1"])
        )
        assert (
            float(full["delta"]) == 5750000
            and float(partial["delta"]) == 3250000
            and revision() == rev
        )
        record(
            "costs",
            potential=1600000,
            confirmed=0,
            alternatives=2,
            first_year=[full["delta"], partial["delta"]],
        )
        answer = assistant("analyst", "Price", "impact_analysis")
        assert "purchasePrice" in answer["facts"][0][0]
        link = answer["facts"][0][1]
        assert call(link.lstrip("/"))[0]["version"] == "2.1"
        finance = assistant("director", "PILOT-01", "license_review")
        snapshot = parse_qs(urlparse(finance["snapshot"]).query)["snapshot"][0]
        assert call("assistant/snapshots/" + snapshot, "director")["revision"] == rev
        record(
            "assistant-queue", mode="explicit tools", link=link, finance_snapshot=True
        )
        before = counts()
    with application() as client:
        assert counts() == before
        assert call(
            "health/instances?environment=PROD&event_id=" + str(incident), "ops"
        )["captured"]
        assert len(call("initiatives", "director")) == 2
        assert call("alias-decisions")["rows"][0]["record"]["system_id"] == "ERP"
        assert call("assistant/snapshots/" + snapshot, "director")["revision"] == rev
        inventory(systems, 0)
        inventory(flows, 0)
        inventory(fields, 0)
        call("sources/directory", "security", directory)
        for k in messages:
            assert run_feed(k)["created"] == 0
        assert (
            counts() == before
            and not call("costs/import", "finance", ledger)["changes"]
        )
        record("restart-and-replay", **before, duplicates=[0, 3], new_proposals=0)
print(json.dumps(evidence, ensure_ascii=False, indent=2))
if os.getenv("JOURNEY_RECORD"):
    Path(os.environ["JOURNEY_RECORD"]).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
    )
