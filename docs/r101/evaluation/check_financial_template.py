"""Replay observed read-only finance tool calls in a transaction rolled back after comparison."""

import hashlib
import json
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from apps.api.assistant import execute
from apps.api.core import tx
from apps.api.db import engine

HERE = Path(__file__).resolve().parent
TOOLS = {"calculate_tco", "license_review", "compare_capabilities"}


def lines(c, result):
    if not result.get("snapshot"):
        return []
    key = parse_qs(urlsplit(result["snapshot"]).query)["snapshot"][0]
    return c.execute(
        "select evidence->'lines' as lines from assistant_snapshots where id=%s", (key,)
    ).fetchone()["lines"]


def run():
    if not (
        os.environ.get("EZ_DEMO") == "1"
        and os.environ.get("DB_NAME") == engine.url.database == "ezarch_eval"
        and engine.url.host == "127.0.0.1"
    ):
        raise SystemExit("Local synthetic evaluation only")
    output = []
    with tx() as c:
        if not c.execute(
            "select 1 from org where dataset='north' and rev=1"
        ).fetchone():
            raise SystemExit("North demo revision 1 required")
        c.execute("savepoint compare_only")
        for filename in ["original-1", "held-1", "held-2", "held-3"]:
            for line in (HERE / (filename + ".jsonl")).read_text().splitlines():
                trace = json.loads(line)
                tool = trace.get("selected")
                if tool not in TOOLS:
                    continue
                previous = c.execute(
                    "select actor,result from jobs where id=%s and kind='assistant' and status='done'",
                    (trace["job"],),
                ).fetchone()
                expected = previous["result"]
                assert previous["actor"] == trace["role"] and expected["tool"] == tool
                q = expected["resolved_argument"]
                system = (
                    q
                    if tool != "license_review" and q != str(expected["period"])
                    else None
                )
                current = execute(
                    c,
                    previous["actor"],
                    tool,
                    q,
                    period=expected["period"],
                    system=system,
                )
                output.append(
                    {
                        "trace": filename,
                        "case": trace["case"],
                        "tool": tool,
                        "same_facts_and_urls": expected["facts"] == current["facts"],
                        "same_gap": expected["gap"] == current["gap"],
                        "same_lines": lines(c, expected) == lines(c, current),
                    }
                )
        c.execute("rollback to savepoint compare_only")
    if not output:
        raise SystemExit("No financial data")
    sources = {
        str(name): hashlib.sha256(name.read_bytes()).hexdigest()
        for name in (
            Path("apps/api") / (file + ".py")
            for file in (
                "assistant",
                "assistant_evidence",
                "licenses",
                "portfolio",
                "initiatives",
            )
        )
    }
    return {"versions": sources, "rows": output}


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
    if not all(
        r["same_facts_and_urls"] and r["same_gap"] and r["same_lines"]
        for r in report["rows"]
    ):
        raise SystemExit(1)
