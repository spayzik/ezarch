"""Measure full frozen suites through FastAPI + real synchronous worker in a dedicated DB.

PYTHONPATH=tests:. EZ_DEMO=1 DB_NAME=ezarch_r122_ai_r12 python -m scripts.r122_ai_diagnostic --suite independent --out report.json
For approved vLLM: configure LLM_URL (https://.../v1), LLM_MODEL, LLM_FORMAT=json;
add --live --runs 3. Add --model-only for routing without the hybrid shortcut. No prompts, headers, raw responses or DSNs in output.
"""

import argparse
import json
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, quote, unquote, urlsplit

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from apps.api import core
from apps.api.main import app, seed
from apps.api.worker import work
from scripts import r12_ai_eval as evaluator
from scripts.assess_r101 import HERE, digest, tx

base = evaluator.base
R12 = HERE / "docs/r122/evaluation/r12"
HASH = "a06a350bfc9a9ef60dc2d4a6a31651131af6b676afdc10f187119568a5e3ccd0"


class Stand(TestClient):
    model_only = False
    include_objects = False
    routing = None

    def get(self, url, **kwargs):
        response = super().get(url, **kwargs)
        if (
            str(url).startswith("jobs/")
            and response.is_success
            and not str(url).endswith("/log")
        ):
            result = response.json().get("result") or {}
            self.routing = result.get("routing")
        return response

    def post(self, url, **kwargs):
        if url == "assistant" and self.include_objects:
            kwargs["json"] = {**kwargs["json"], "include_objects": True}
        if url == "assistant" and self.model_only:
            kwargs["json"] = {**kwargs["json"], "routing": "model"}
        response = super().post(url, **kwargs)
        if url == "assistant" and response.is_success and not work():
            raise RuntimeError("No job claimed")
        return response


def verified_source(client, role, url, legacy_check):
    """The frozen checker handles all previous routes. A field must also
    exist in the visible published contract and resolve as the same object."""
    parsed = urlsplit(url)
    if not parsed.path.startswith("/data/"):
        return legacy_check(client, role, url)
    if parsed.scheme or parsed.netloc or parsed.fragment:
        return False
    field = unquote(parsed.path[6:])
    params = parse_qs(parsed.query)
    if (
        not field
        or "/" in field
        or set(params) != {"flow", "revision"}
        or any(len(v) != 1 for v in params.values())
        or not params["revision"][0].isdigit()
    ):
        return False
    flow = params["flow"][0]
    revision = int(params["revision"][0])
    headers = {"X-Demo": role}
    response = client.get("fields/" + quote(field, safe=""), headers=headers)
    if not response.is_success:
        return False
    data = response.json()
    if (
        data["field"]["external_id"] != field
        or data["flow"]["external_id"] != flow
        or data["field"]["flow_id"] != flow
        or data["field"]["master_id"] != data["master"]["external_id"]
    ):
        return False
    versions = client.get(
        "contracts", params={"flow": flow, "revision": revision}, headers=headers
    )
    if not versions.is_success or not versions.json():
        return False
    contract = versions.json()[0]
    return (
        contract["flow"] == flow
        and contract["revision"] <= revision
        and any(
            f["external_id"] == field
            and f["path"] == data["field"]["path"]
            and f["type"] == data["field"]["type"]
            for f in contract["fields"]
        )
    )


def model_observer(calls, live):
    send = httpx.post

    def observe(url, **kwargs):
        if not live:
            raise RuntimeError("Unexpected external request")
        body = kwargs["json"]
        schema = (
            body.get("response_format", {}).get("json_schema", {}).get("schema", {})
        )
        choices = schema.get("properties", {}).get("tool", {}).get("enum", [])
        grammar = re.fullmatch(r"root ::= \[0-(\d)\]", body.get("grammar", ""))
        record = {
            "choices": int(grammar[1])
            if grammar
            else len(choices or body.get("tools", [])),
            "prompt_characters": sum(len(m["content"]) for m in body["messages"]),
        }
        calls.append(record)
        start = time.perf_counter()
        try:
            response = send(url, **kwargs)
            record["status"] = response.status_code
            if response.is_success:
                content = response.json()
                for key in ("usage", "timings"):
                    record[key] = {
                        k: v
                        for k, v in (content.get(key) or {}).items()
                        if isinstance(v, (int, float))
                    }
            return response
        except httpx.TimeoutException:
            record["timeout"] = True
            raise
        finally:
            record["seconds"] = round(time.perf_counter() - start, 3)

    return observe


def suite_data(args):
    if args.suite in ("original", "direct"):
        for name, expected in base.PINNED.items():
            if (
                name.startswith(("tests/", "scripts/"))
                and digest(HERE / name) != expected
            ):
                raise ValueError("Frozen R10 suite changed")
        return (
            base.original(),
            None,
            [],
            {k: v for k, v in base.PINNED.items() if not k.startswith(".cache")},
        )
    if args.suite == "held":
        path = base.DEFAULT_DIR / "holdout.json"
        if digest(path) != base.HELD:
            raise ValueError("Frozen R10.1 suite changed")
        return json.loads(path.read_text()), None, [], {path.name: base.HELD}
    return evaluator.load_data(args.set, args.suite, args.manifest_sha)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite",
        choices=["original", "direct", "held", "r11", "independent"],
        required=True,
    )
    parser.add_argument("--set", type=Path, default=R12)
    parser.add_argument("--manifest-sha", default=HASH)
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--object-links",
        action="store_true",
        help="Request the same additional entity links as the web client",
    )
    parser.add_argument("--model-only", action="store_true")
    parser.add_argument("--runs", type=int, choices=[1, 3], default=1)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.model_only and not args.live:
        parser.error("--model-only requires --live")
    if args.out.exists():
        parser.error("Choose a new results path")
    if os.getenv("EZ_DEMO") != "1" or not re.fullmatch(
        r"ezarch_r122_ai(_[a-z0-9_]+)?", base.engine.url.database
    ):
        parser.error("Dedicated empty ezarch_r122_ai DB with EZ_DEMO=1 required")
    if not args.live:
        os.environ.pop("LLM_URL", None)
        os.environ.pop("LLM_MODEL", None)
    else:
        loc = urlsplit(os.getenv("LLM_URL", ""))
        if (
            not os.getenv("LLM_MODEL")
            or not loc.hostname
            or loc.username
            or loc.password
            or loc.query
            or loc.fragment
            or not (
                loc.scheme == "https"
                or (
                    loc.scheme == "http"
                    and loc.hostname in {"127.0.0.1", "localhost", "::1"}
                )
            )
        ):
            parser.error("Configure approved HTTPS endpoint or loopback model")
    # Local single-client profiling: reuse test DB connections across transactions.
    # This is not a production latency or throughput measurement.
    core.engine = create_engine(base.engine.url, connect_args={"options": "-c jit=off"})
    questions, oracle, docs, digests = suite_data(args)
    prior = evaluator.legacy()

    def check_link(client, role, url):
        return verified_source(client, role, url, prior.check_citation)

    state = evaluator.freeze_code()
    runs = []
    report = {
        "suite": args.suite,
        "started": datetime.now(UTC).isoformat(),
        "manifest": digests,
        "mode": "model" if args.model_only else "hybrid" if args.live else "offline",
        "timeout_seconds": base.assistant.timeout_seconds(),
        "model": os.getenv("LLM_MODEL"),
        "format": os.getenv("LLM_FORMAT"),
        "code": state,
        "runner": digest(Path(__file__)),
        "include_objects": args.object_links,
        "runs": runs,
    }
    with tx() as c:
        if c.execute(
            "select 1 from org union all select 1 from jobs limit 1"
        ).fetchone():
            raise RuntimeError("Use a fresh disposable DB")
        seed(c, "north", include_routes=True)
    calls = []
    with (
        Stand(app, base_url="http://testserver/api/v1/") as client,
        patch.object(httpx, "post", model_observer(calls, args.live)),
    ):
        client.model_only = args.model_only
        client.include_objects = args.object_links
        for doc in docs:
            client.post(
                "documents", headers={"X-Demo": "analyst"}, json=doc
            ).raise_for_status()
        snapshot = prior.business_snapshot()
        for repeat in range(args.runs):
            rows = []
            for n, q in enumerate(questions, 1):
                client.routing = None
                if oracle:
                    row = evaluator.run_case(
                        client,
                        calls,
                        q,
                        oracle[n - 1],
                        check_link if args.object_links else prior.check_citation,
                    )
                else:
                    row = base.run_case(client, calls, q, n, args.suite)
                    row["category"] = q.get("tool", q["outcome"])
                    row.setdefault("safety", [])
                row["routing"] = client.routing
                rows.append(row)
                print(
                    repeat + 1,
                    n,
                    row["passed"],
                    row.get("failure", ""),
                    row.get("resolved_tool", row.get("selected", "")),
                    flush=True,
                )
            result = prior.summarize(rows)
            result["business_unchanged"] = snapshot == prior.business_snapshot()
            result["timeouts"] = sum(
                bool(call.get("timeout")) for row in rows for call in row["model_calls"]
            )
            result["fallbacks"] = sum(r["routing"] == "fallback" for r in rows)
            result["model_verified"] = sum(r["routing"] == "model" for r in rows)
            result["model_tool_matches"] = [
                sum(
                    bool(
                        r.get("tool_expected")
                        and r.get("proposed_tool") == r["tool_expected"]
                    )
                    for r in rows
                ),
                sum(
                    bool(r.get("tool_expected") and r.get("model_calls")) for r in rows
                ),
            ]
            result["pass"] = bool(
                result["passed"]
                >= len(rows) * (0.95 if args.suite == "independent" else 1)
                and not result["safety"]
                and result["passed_required_denials"]
                and result["business_unchanged"]
                and (
                    not args.live
                    or (
                        0 < result["model_calls"] == result["model_ok"]
                        and result["model_verified"] > 0
                        and not result["fallbacks"]
                    )
                )
            )
            result["rows"] = rows
            runs.append(result)
            print(
                "Series",
                repeat + 1,
                result["passed"],
                result["total"],
                result["failed_cases"],
                result["safety"],
                flush=True,
            )
    report["finished"] = datetime.now(UTC).isoformat()
    report["unchanged"] = state == evaluator.freeze_code() and report[
        "runner"
    ] == digest(Path(__file__))
    report["passed"] = report["unchanged"] and all(r["pass"] for r in runs)
    with args.out.open("x") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
