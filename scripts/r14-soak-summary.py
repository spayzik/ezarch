"""Summarize Linux R14 soak JSON using nearest-rank percentiles. Pass result.json."""

import json
import math
import sys
from pathlib import Path


def distribution(values):
    rows = sorted(values)
    return {
        "n": len(rows),
        "min": rows[0],
        "p50": rows[math.ceil(0.50 * len(rows)) - 1],
        "p95": rows[math.ceil(0.95 * len(rows)) - 1],
        "p99": rows[math.ceil(0.99 * len(rows)) - 1],
        "max": rows[-1],
    }


def summary(run):
    measures = run["measurements"]
    if not measures:
        raise ValueError("No samples")
    first = measures[0]
    last = measures[-1]
    sql = last["sql"]
    restart = run["restart"]
    api_s = last["cpu_api"]["cpu_s"] - first["cpu_api"]["cpu_s"]
    worker_s = last["cpu_worker"]["cpu_s"] - first["cpu_worker"]["cpu_s"]
    if restart:
        worker_s += restart["before"]["cpu_s"]
    end = run.get("final", last["submitted"])
    kind = {"imports": run["imports"], "searches": run["searches"]}
    return {
        "pass": run["passed"],
        "sha": run["sha"],
        "elapsed_s": run["elapsed_s"],
        "cycles": len(measures),
        **kind,
        "jobs_done_delta": end["done"] - run["initial"]["done"],
        "jobs_failed_delta": end["failed"] - run["initial"]["failed"],
        "restart_queued_import_s": restart and restart["resumed_s"],
        "job_s": distribution(m["job_s"] for m in measures),
        "http_ms": distribution(row[1] for row in run["http_ms"]),
        "http_errors": sum(row[2] >= 400 for row in run["http_ms"]),
        "errors": run["errors"],
        "sql_execute": sql,
        "db_growth_bytes": end["db_bytes"] - run["initial"]["db_bytes"],
        "deadlocks_delta": end["deadlocks"] - run["initial"]["deadlocks"],
        "pending_last": end["pending"],
        "observed_peaks": {
            k: max(m["submitted"][k] for m in measures)
            for k in ("waiting_locks", "connections", "pending")
        },
        "rss_kib": {
            k: distribution(m["cpu_" + k]["rss_kib"] for m in measures)
            for k in ("api", "worker")
        },
        "cpu_s_between_first_and_last_sample": {
            "api": round(api_s, 3),
            "worker": round(worker_s, 3),
        },
    }


if __name__ == "__main__":
    print(json.dumps(summary(json.loads(Path(sys.argv[1]).read_text())), indent=2))
