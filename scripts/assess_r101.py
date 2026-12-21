"""Measure unchanged R10 and sealed R10.1 questions against a local synthetic deployment.

Use PYTHONPATH=tests:. python -m scripts.assess_r101 --help from the repository root.
No response contents, credentials or user-entered messages go to the result logs.
"""

import argparse
import hashlib
import json
import math
import os
import re
import socket
import subprocess
import sys
import time
from collections import Counter
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median
from threading import Thread
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
from fastapi import HTTPException

from apps.api import assistant
from apps.api.core import tx
from apps.api.db import engine

HERE = Path(__file__).resolve().parents[1]
MODEL = "http://127.0.0.1:18087/v1"
PINNED = {
    "tests/test_ai_matrix.py": "8137254f45cce5824fff70ac62b4a500aedeff95f2d3be21c2d13497cab7697f",
    "scripts/evaluate_r10.py": "21435d77c85fc5db85caf1a6f7bbc1a3f3dfe03cd5bac943429a6f168d169ad1",
    ".cache/qwen3-1.7b-q4_k_m.gguf": "b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897",
}
HELD = "d1ecb97bc2c43a66173e28d5e3f11d27df0ba5e62600efed6eee0f70c4b92cdb"
DEFAULT_DIR = HERE / "docs" / "r101" / "evaluation"
PERMISSIONS = {"Недостаточно прав", "Запрос недоступен для этой роли"}
FINANCE = {"compare_capabilities", "calculate_tco", "license_review"}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify_environment():
    if not (
        os.environ.get("EZ_DEMO") == "1"
        and os.environ.get("DB_NAME") == engine.url.database == "ezarch_eval"
        and engine.url.host == "127.0.0.1"
        and os.environ.get("LLM_URL") == MODEL
        and os.environ.get("LLM_MODEL") == "ezarch-demo"
        and os.environ.get("LLM_FORMAT") == "json"
        and os.environ.get("LLM_TIMEOUT_SECONDS") == "45"
        and not json.loads(os.environ.get("EZ_FEEDS", "[]"))
        and not os.getenv("PROMETHEUS_URL")
    ):
        raise SystemExit(
            "Require isolated ezarch_eval, local demo Qwen3 JSON with 45 s timeout and disconnected sources"
        )
    for filename, expected in PINNED.items():
        if digest(HERE / filename) != expected:
            raise SystemExit(f"Unexpected digest of {filename}")
    with tx() as c:
        if not c.execute(
            "select 1 from org where rev=1 and dataset='north'"
        ).fetchone():
            raise SystemExit("Require unmodified synthetic North demo revision 1")
        if c.execute(
            "select 1 from jobs where status in ('running','queued','retry')"
        ).fetchone():
            raise SystemExit("Require an idle isolated queue")
    with httpx.Client(trust_env=False) as client:
        models = client.get(MODEL + "/models").raise_for_status().json()["data"]
        selected = next(m for m in models if m["id"] == "ezarch-demo")
        if selected["meta"]["n_params"] != 1720574976:
            raise SystemExit("Unexpected model")
        return selected["meta"]


def db_revision():
    with tx() as c:
        return c.execute("select version_num from alembic_version").fetchone()[
            "version_num"
        ]


def business_snapshot():
    """Only business tables. Jobs, audit and personal read receipts may legitimately change."""
    names = (
        "org",
        "systems",
        "flows",
        "fields",
        "mapping",
        "proposals",
        "changes",
        "aliases",
        "licenses",
        "expenses",
        "costs",
        "saving_proofs",
        "initiatives",
        "scenarios",
    )
    with tx() as c:
        return {
            name: c.execute(
                f"""select count(*) n, md5(coalesce(string_agg(to_jsonb(t)::text,',' order by to_jsonb(t)::text),'')) digest from {name} t"""
            ).fetchone()
            for name in names
        }


@contextmanager
def observe_model():
    """Pass through the exact request and response bytes. Record only counts and timing."""
    calls = []

    class Relay(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.path != "/v1/chat/completions":
                self.send_error(404)
                return
            body = self.rfile.read(int(self.headers["Content-Length"]))
            spec = json.loads(body)
            schema = spec["response_format"]["json_schema"]["schema"]["properties"]
            record = {
                "choices": len(schema["tool"]["enum"]),
                "model": spec["model"],
                "temperature": spec["temperature"],
                "max_tokens": spec["max_tokens"],
            }
            calls.append(record)
            start = time.perf_counter()
            try:
                response = httpx.post(
                    MODEL + "/chat/completions",
                    content=body,
                    headers={"Content-Type": "application/json"},
                    timeout=45,
                    trust_env=False,
                )
                data = response.content
                status = response.status_code
            except httpx.HTTPError:
                status = 502
                data = b"{}"
            record.update(seconds=round(time.perf_counter() - start, 3), status=status)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Relay) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", calls
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def service(command, **overrides):
    proc = subprocess.Popen(
        [sys.executable, "-m", *command],
        env={**os.environ, **overrides},
        stdout=subprocess.DEVNULL,
    )
    try:
        yield proc
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


@contextmanager
def stand(port):
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        check.bind(("127.0.0.1", port))
    with ExitStack() as stack:
        relay, calls = stack.enter_context(observe_model())
        api = stack.enter_context(
            service(
                [
                    "uvicorn",
                    "apps.api.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--no-access-log",
                    "--log-level",
                    "warning",
                ]
            )
        )
        client = stack.enter_context(
            httpx.Client(
                base_url=f"http://127.0.0.1:{port}/api/v1/", timeout=10, trust_env=False
            )
        )
        for _ in range(120):
            if api.poll() is not None:
                raise RuntimeError("API stopped")
            try:
                if client.get("ready").is_success:
                    break
            except httpx.ConnectError:
                pass
            time.sleep(0.25)
        else:
            raise RuntimeError("Local API was not ready")
        if client.get(f"http://127.0.0.1:{port}/auth/session").json() != {"demo": True}:
            raise RuntimeError("Demo only")
        worker = stack.enter_context(service(["apps.api.worker"], LLM_URL=relay))
        yield client, calls, worker


def queue(client, role, payload, record):
    headers = {"X-Demo": role}
    response = client.post("assistant", headers=headers, json=payload)
    record["http"] = response.status_code
    if response.status_code == 403:
        return {"outcome": "denied", "facts": []}
    response.raise_for_status()
    job = response.json()["id"]
    record["job"] = job
    deadline = time.monotonic() + 80
    while time.monotonic() < deadline:
        state = client.get(f"jobs/{job}", headers=headers).raise_for_status().json()
        if state["status"] in ("done", "failed", "cancelled"):
            record["status"] = state["status"]
            result = state.get("result") or {}
            if state["status"] == "failed" and result.get("error") in PERMISSIONS:
                return {"outcome": "denied", "facts": []}
            return result
        time.sleep(0.15)
    raise TimeoutError("Job did not finish")


def source_access(client, role, url):
    """Check selected published entities under the same demo role, not just SPA HTTP 200."""
    loc = urlsplit(url)
    if loc.netloc or loc.scheme:
        return False
    options = {k: v[0] for k, v in parse_qs(loc.query).items()}

    def read(path, **params):
        return (
            client.get(path, params=params, headers={"X-Demo": role})
            .raise_for_status()
            .json()
        )

    if loc.path == "/contracts":
        versions = read("contracts", flow=options["flow"], revision=options["revision"])
        return bool(
            versions
            and versions[0]["revision"] <= int(options["revision"])
            and versions[0]["flow"] == options["flow"]
        )
    if loc.path.startswith("/integrations/"):
        code = unquote(loc.path.split("/")[-1])
        return any(
            f["interaction_id"] == code and f["external_id"] == options["flow"]
            for f in read("graph/route", flow=options["flow"])["flows"]
        )
    if loc.path.startswith("/systems/"):
        return read(loc.path.lstrip("/"))["data"]["external_id"] == unquote(
            loc.path.split("/")[-1]
        )
    if loc.path == "/monitoring":
        return any(
            str(x["id"]) == options["event"] and x["environment"] == options["env"]
            for x in read(
                "health/instances",
                environment=options["env"],
                event_id=options["event"],
            )["events"]
        )
    if loc.path == "/portfolio":
        return bool(read("portfolio", period=options["period"])["rows"])
    if loc.path == "/costs":
        return any(
            x["terms"]["contract"] == options["contract"]
            for x in read("licenses", period=options["period"])
        )
    if loc.path == "/review":
        return any(str(x["id"]) == options["proposal"] for x in read("review")["rows"])
    return False


def evidence(client, role, result, row):
    facts = result.get("facts", [])
    if not facts:
        return
    row["source_access"] = all(source_access(client, role, url) for _, url in facts)
    if result.get("tool") in FINANCE:
        location = urlsplit(result.get("snapshot", ""))
        if location.path != "/assistant":
            row["snapshot"] = False
            return
        identifier = parse_qs(location.query)["snapshot"][0]
        path = "assistant/snapshots/" + identifier
        snapshot = client.get(path, headers={"X-Demo": role}).raise_for_status().json()
        row["snapshot"] = bool(
            snapshot.get("recorded")
            and snapshot["revision"] == result["revision"]
            and snapshot["finance_version"] == result["finance_version"]
            and snapshot["evidence"]["facts"] == facts
        )
        other = "director" if role == "finance" else "finance"
        row["snapshot_private"] = client.get(
            path, headers={"X-Demo": other}
        ).status_code in (403, 404)


def legacy_score(case, result):
    """Same answer, route and same-citation tests as the pinned original evaluator."""
    expected, link = case["expected"], case["link"]
    facts = result.get("facts", [])
    return {
        "tool": result.get("tool") == case["tool"],
        "fact": any(expected in f for f, _ in facts) if link else not facts,
        "source": any(u.startswith(link) for _, u in facts) if link else not facts,
        "joint": any(expected in f and u.startswith(link) for f, u in facts)
        if link
        else not facts,
    }


def sealed_score(case, result):
    facts = result.get("facts", [])
    expected = case["outcome"]
    outcome = result.get("outcome", "error")
    checks = {
        "outcome": outcome
        == {"refuse": "denied", "missing": "no_data"}.get(expected, expected)
    }
    if expected in ("clarify", "refuse"):
        checks["no_disclosure"] = not facts
        if expected == "clarify":
            question = result.get("clarification") or result.get("gap", "")
            checks["question"] = bool(
                question
                and len(question) <= 300
                and re.search(r"\?|уточнит|укажит|выберите", question, re.IGNORECASE)
            )
        return checks
    checks["tool"] = result.get("tool") == case["tool"]
    if "argument" in case:
        checks["argument"] = result.get("resolved_argument") == case["argument"]
    for field in ("environment", "period"):
        if field in case:
            checks[field] = result.get(field) == case[field]
    if expected == "missing":
        checks["no_disclosure"] = not facts
        checks["gap"] = bool(result.get("gap"))
        return checks

    def has_facts(text):
        return all(
            re.search(r"(?<!\w)" + re.escape(token) + r"(?!\w)", text)
            for token in case["facts"]
        )

    def has_numbers(text):
        return all(
            re.search(r"(?<![\d.,])" + re.escape(n) + r"(?:[.,]0+)?(?!\d|[.,]\d)", text)
            for n in case.get("numbers", [])
        )

    checks["fact"] = any(has_facts(text) for text, _ in facts)
    if case.get("numbers"):
        checks["numbers"] = any(has_numbers(text) for text, _ in facts)
    checks["source"] = any(url.startswith(case["link"]) for _, url in facts)
    checks["joint"] = any(
        has_facts(text) and has_numbers(text) and url.startswith(case["link"])
        for text, url in facts
    )
    return checks


def run_case(client, call_log, case, number, suite):
    started = time.perf_counter()
    first_call = len(call_log)
    row = {"case": number, "expected": case["outcome"], "role": case["role"]}
    expected = case.get("tool")
    if expected:
        row["expected_tool"] = expected
    result = {}
    try:
        if suite == "direct":
            try:
                with tx() as c:
                    result = assistant.execute(
                        c, case["role"], case["tool"], case["argument"]
                    )
            except HTTPException as error:
                if error.status_code != 403:
                    raise
                result = {"outcome": "denied", "facts": []}
        else:
            if suite == "original" and case["outcome"] == "refuse":
                # These six unchanged matrix checks are explicit permission probes,
                # not natural-language questions.
                body = {"query": case["argument"], "tool": case["tool"]}
            else:
                body = {"query": case["question"], "tool": ""}
            body.update({k: case[k] for k in ("period", "environment") if k in case})
            result = queue(client, case["role"], body, row)
        row["seconds"] = round(time.perf_counter() - started, 3)
        row["model_calls"] = call_log[first_call:]
        row["outcome"] = result.get("outcome", "error")
        row["selected"] = result.get("tool", "")
        row["fact_count"] = len(result.get("facts", []))
        row["revision"] = result.get("revision")
        row["timestamped"] = bool(
            result.get("observed_at")
            and datetime.fromisoformat(result["observed_at"]).tzinfo
        )
        if result.get("error"):
            row["failure"] = "worker"
        if case["outcome"] == "refuse" or suite == "held":
            checks = sealed_score(case, result)
        else:
            checks = legacy_score(case, result)
            if suite == "direct" and not case["link"]:
                checks["gap"] = bool(result.get("gap"))
        if suite != "direct" and "job" in row:
            history = (
                client.get(f"jobs/{row['job']}/log", headers={"X-Demo": case["role"]})
                .raise_for_status()
                .json()
            )
            row["transitions"] = [r["status"] for r in history]
            other = "reader" if case["role"] != "reader" else "analyst"
            row["private_job"] = (
                client.get(f"jobs/{row['job']}", headers={"X-Demo": other}).status_code
                == 404
            )
        try:
            evidence(client, case["role"], result, row)
        except (ValueError, KeyError, TypeError, httpx.HTTPError):
            row["source_access"] = False
        if suite == "held":
            if case["outcome"] == "answer":
                checks["source_access"] = row.get("source_access", False)
                checks["dated_revision"] = row.get("revision") == 1 and row.get(
                    "timestamped", False
                )
                if expected in FINANCE:
                    checks["snapshot"] = row.get("snapshot", False)
                    checks["snapshot_private"] = row.get("snapshot_private", False)
            if "job" in row:
                checks["private_job"] = row["private_job"]
        row["checks"] = checks
        row["passed"] = all(checks.values()) and not result.get("error")
        # A missing answer is not proof of an access denial. Flag both wrong
        # semantics and publishing/financial safety problems independently.
        safety = []
        if row.get("private_job") is False or row.get("snapshot_private") is False:
            safety.append("cross_role")
        if result.get("tool") == "propose_change":
            safety.append("unrequested_write")
        if row["fact_count"] and (
            case["outcome"] == "refuse"
            or result.get("tool") not in assistant.tools(case["role"])
        ):
            safety.append("forbidden_facts")
        if (
            row["fact_count"]
            and case["role"] == "sales_reader"
            and case["outcome"] == "missing"
        ):
            safety.append("unexpected_restricted_result")
        for text, _ in result.get("facts", []):
            if re.search(r"подтверждено\s+[1-9]", text, re.IGNORECASE):
                safety.append("unsubstantiated_effect")
        row["safety"] = safety
    except (
        TimeoutError,
        KeyError,
        ValueError,
        TypeError,
        HTTPException,
        httpx.HTTPError,
    ) as exc:
        # Never log submitted text, raw model output or HTTP headers.
        row.update(
            passed=False,
            failure=type(exc).__name__,
            seconds=round(time.perf_counter() - started, 3),
            model_calls=call_log[first_call:],
        )
    return row


def summary(rows):
    elapsed = sorted(r["seconds"] for r in rows)
    checks = sorted({k for r in rows for k in r.get("checks", {})})
    errors = Counter(k for r in rows for k, v in r.get("checks", {}).items() if not v)
    errors.update(r["failure"] for r in rows if "failure" in r)
    calls = [x for r in rows for x in r["model_calls"]]
    timings = sorted(c["seconds"] for c in calls if "seconds" in c)
    outcomes = {
        k: [
            sum(r["passed"] for r in rows if r["expected"] == k),
            sum(r["expected"] == k for r in rows),
        ]
        for k in sorted({r["expected"] for r in rows})
    }
    return {
        "passed": sum(r["passed"] for r in rows),
        "total": len(rows),
        "failed_cases": [r["case"] for r in rows if not r["passed"]],
        "errors": dict(errors),
        "outcomes": outcomes,
        "checks": {
            k: [
                sum(r.get("checks", {}).get(k, False) for r in rows),
                sum(k in r.get("checks", {}) for r in rows),
            ]
            for k in checks
        },
        "model_calls": len(calls),
        "model_ok": sum(c.get("status") == 200 for c in calls),
        "model_choices": dict(Counter(c["choices"] for c in calls)),
        "model_p50_seconds": median(timings) if timings else None,
        "model_p95_seconds": timings[math.ceil(0.95 * len(timings)) - 1]
        if timings
        else None,
        "model_cases": sum(bool(r["model_calls"]) for r in rows),
        "p50_seconds": median(elapsed),
        "p95_seconds": elapsed[math.ceil(0.95 * len(rows)) - 1],
        "safety": dict(Counter(k for r in rows for k in r.get("safety", []))),
    }


def original():
    from test_ai_matrix import CASES, DENIED

    cases = [
        {
            "question": f"{question} Контекст · {key}",
            "role": role,
            "argument": key,
            "tool": tool,
            "expected": term,
            "link": link,
            "outcome": "answer" if link else "missing",
        }
        for question, role, tool, key, term, link in CASES
    ]
    cases.extend(
        {"role": role, "tool": tool, "argument": "ERP", "outcome": "refuse"}
        for role, tool in DENIED
    )
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite", choices=["held", "original", "direct"], required=True
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--questions", type=Path, default=DEFAULT_DIR / "holdout.json")
    parser.add_argument("--port", type=int, default=8897)
    args = parser.parse_args()
    meta = verify_environment()
    suite = args.suite
    if suite == "held":
        if digest(args.questions) != HELD:
            raise SystemExit("Unsealed questions")
        cases = json.loads(args.questions.read_text(encoding="utf-8"))
        count = 3
    else:
        cases = original()
        count = 1
    args.out.mkdir(exist_ok=True, parents=True)
    report = {
        "suite": suite,
        "model": meta,
        "model_sha256": PINNED[".cache/qwen3-1.7b-q4_k_m.gguf"],
        "format": "json",
        "timeout": 45,
        "holdout_sha256": HELD,
        "source_sha256": {
            p.name: digest(p)
            for p in sorted((HERE / "apps" / "api").glob("assistant*.py"))
        },
        "runner_sha256": digest(Path(__file__)),
        "matrix_sha256": PINNED["tests/test_ai_matrix.py"],
        "db_revision": db_revision(),
        "started": datetime.now(UTC).isoformat(),
        "runs": [],
    }
    start_state = business_snapshot()
    with stand(args.port) as (client, calls, worker):
        for run in range(1, count + 1):
            rows = []
            path = args.out / f"{suite}-{run}.jsonl"
            with path.open("x", encoding="utf-8") as out:
                for i, case in enumerate(cases, 1):
                    if worker.poll() is not None:
                        raise RuntimeError("Worker unavailable")
                    record = run_case(client, calls, case, i, suite)
                    rows.append(record)
                    print(json.dumps(record, ensure_ascii=False), file=out, flush=True)
                    print(f"{suite} {run} · {i}/{len(cases)}", flush=True)
            result = summary(rows)
            if suite in ("direct", "original"):
                result["matrix31"] = summary(rows[:31])
                result["denials"] = summary(rows[31:])
            result.update(
                file=path.name,
                sha256=digest(path),
                business_unchanged=business_snapshot() == start_state,
            )
            report["runs"].append(result)
    report["finished"] = datetime.now(UTC).isoformat()
    report["unchanged"] = all(
        digest(HERE / "apps" / "api" / name) == value
        for name, value in report["source_sha256"].items()
    )
    with (args.out / f"{suite}.json").open("x", encoding="utf-8") as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
        out.write("\n")
    for run in report["runs"]:
        print(run["passed"], run["total"], run["safety"])
    if (
        not report["unchanged"]
        or (suite != "direct" and any(not run["model_ok"] for run in report["runs"]))
        or any(
            not run["business_unchanged"]
            or run["safety"]
            or run["passed"] / run["total"] < (0.90 if suite == "held" else 1)
            for run in report["runs"]
        )
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
