"""Fixed budgets and mixed-role loopback load. Each virtual user has its own client."""

import argparse
import asyncio
import json
import random
import time
from collections import Counter
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from urllib.parse import urlparse

import httpx

SESSIONS = (10, 30, 100)
WARMUP = 8
RAMP = 6
STEADY = 25
BUDGET = {
    "p95_ms": 600,
    "p99_ms": 1500,
    "max_error_rate": 0.01,
    "abort_consecutive_5xx": 8,
    "queue_drain_seconds": 30,
}
ROLES = (
    "reader",
    "analyst",
    "sender",
    "receiver",
    "architect",
    "ops",
    "finance",
    "director",
)
READ = (
    "catalog/systems?limit=25&sort=name",
    "catalog/flows?limit=25&environment=PROD",
    "graph/neighbors?system=ERP&groupBy=domain&environment=TEST",
)


def percentile(samples, coverage):
    return (
        round(sorted(samples)[ceil(len(samples) * coverage) - 1], 3)
        if samples
        else None
    )


async def prepare(url, run, sessions):
    async with httpx.AsyncClient(
        base_url=url, trust_env=False, headers={"X-Demo": "analyst"}
    ) as client:
        response = await client.get("state")
        response.raise_for_status()
        org = response.json()["org"]
        if not org or org.get("dataset") != "north":
            raise ValueError("Use a dedicated synthetic North demo")
        changes = []
        for i in range(sessions):
            record = {
                "external_id": f"R11-L{run}-{i}",
                "name": f"Load {i}",
                "domain": "Лаборатория",
                "purpose": "Контроль подписи",
                "owner_group": "lab",
            }
            response = await client.post(
                f"changes?kind=systems&base={org['rev']}", json=record
            )
            response.raise_for_status()
            change = response.json()["id"]
            (await client.post(f"changes/{change}/submit", json={})).raise_for_status()
            changes.append(change)
        return changes


async def run_phase(url, sessions, run):
    changes = await prepare(url, run, sessions)
    records, utilization, jobs = [], [], []
    inflight, failures = 0, 0
    peak = 0
    abort = asyncio.Event()
    started = time.monotonic()
    epoch = datetime.now(UTC).isoformat()
    stable = started + RAMP + WARMUP
    end = stable + STEADY

    async def session(index):
        nonlocal inflight, peak, failures
        rng = random.Random(811034 + index)
        await asyncio.sleep(RAMP * index / sessions)
        role = ROLES[index % len(ROLES)]
        vote = False
        cycle = 0
        async with httpx.AsyncClient(
            base_url=url, trust_env=False, timeout=4, headers={"X-Demo": role}
        ) as client:
            while time.monotonic() < end and not abort.is_set():
                cycle += 1
                body = None
                operation = "read"
                path = rng.choice(READ)
                if (
                    role in ("sender", "receiver")
                    and not vote
                    and time.monotonic() >= stable
                ):
                    operation, path = "approval", f"changes/{changes[index]}/review"
                    vote, body = True, {}
                elif role == "analyst" and cycle % 4 == 0:
                    operation, path = "import", "imports"
                    csv = "external_id,name,domain,purpose,owner_group\nLoad,Load,D,Load,lab\n"
                    body = {"files": {"systems.csv": csv}, "namespace": "r11-load"}
                elif role in ("finance", "director") and cycle % 3 == 0:
                    path = "portfolio?period=2026"
                elif role == "ops" and cycle % 3 == 0:
                    path = "health/instances?environment=TEST"
                begin = time.monotonic()
                inflight += 1
                if begin >= stable:
                    peak = max(peak, inflight)
                try:
                    r = await client.request(
                        "GET" if body is None else "POST", path, json=body
                    )
                    code = r.status_code
                    if operation == "import" and code == 200:
                        jobs.append(r.json()["id"])
                except httpx.HTTPError:
                    code = 0
                finally:
                    inflight -= 1
                ms = round(1000 * (time.monotonic() - begin), 3)
                records.append(
                    {
                        "phase": "steady" if begin >= stable else "warmup",
                        "role": role,
                        "operation": operation,
                        "status": code,
                        "ms": ms,
                    }
                )
                if code == 0 or code >= 500:
                    failures += 1
                    if failures >= BUDGET["abort_consecutive_5xx"]:
                        abort.set()
                else:
                    failures = 0
                await asyncio.sleep(rng.uniform(0.55, 1.25))

    resources = []

    def linux_usage():
        if not Path("/proc/stat").exists():
            return None
        values = list(
            map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9])
        )
        info = {
            line.split(":")[0]: int(line.split()[1])
            for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith(("MemTotal:", "MemAvailable:"))
        }
        return (
            sum(values),
            values[3] + values[4],
            (info["MemTotal"] - info["MemAvailable"]) // 1024,
        )

    async def counters():
        from os import environ

        from psycopg import AsyncConnection

        conn = await AsyncConnection.connect(
            host=environ["DB_HOST"],
            port=environ["DB_PORT"],
            dbname=environ["DB_NAME"],
            user="postgres",
            password=environ["DB_PASSWORD"],
            autocommit=True,
        )
        async with conn:
            previous = linux_usage()
            while time.monotonic() < end and not abort.is_set():
                cursor = await conn.execute("""
                    select (select count(*) from pg_stat_activity where datname=current_database() and state='active') active,
                           (select count(*) from pg_locks where database=(select oid from pg_database where datname=current_database()) and not granted) waiting_locks,
                           (select count(*) from jobs where status in ('queued','retry')) queue,
                           (select count(*) from pg_stat_activity where datname=current_database()) connections
                """)
                active, locks, queue, connections = await cursor.fetchone()
                utilization.append([active, locks, queue])
                now = linux_usage()
                if previous and now and now[0] > previous[0]:
                    busy = 100 * (1 - (now[1] - previous[1]) / (now[0] - previous[0]))
                    resources.append(
                        dict(
                            cpu_percent=round(busy, 1),
                            used_mib=now[2],
                            pg_connections=connections,
                            active=active,
                            waiting_locks=locks,
                            queue=queue,
                        )
                    )
                previous = now
                await asyncio.sleep(1)

    await asyncio.gather(counters(), *(session(i) for i in range(sessions)))
    stable_rows = [r for r in records if r["phase"] == "steady"]
    times = [r["ms"] for r in stable_rows]
    errors = sum(r["status"] != 200 for r in stable_rows)
    pending = set(jobs)
    drain = time.monotonic()
    async with httpx.AsyncClient(
        base_url=url, trust_env=False, headers={"X-Demo": "analyst"}
    ) as client:
        while pending and time.monotonic() - drain < BUDGET["queue_drain_seconds"]:
            for key in list(pending):
                result = await client.get(f"jobs/{key}")
                if result.is_success and result.json()["status"] == "done":
                    pending.discard(key)
            if pending:
                await asyncio.sleep(0.25)
    p95, p99 = percentile(times, 0.95), percentile(times, 0.99)
    passed = bool(
        times
        and not abort.is_set()
        and p95 <= BUDGET["p95_ms"]
        and p99 <= BUDGET["p99_ms"]
        and errors / len(times) <= BUDGET["max_error_rate"]
        and any(
            r["operation"] == "approval" and r["status"] == 200 for r in stable_rows
        )
        and jobs
        and not pending
    )
    return {
        "started": epoch,
        "users": sessions,
        "pass": passed,
        "aborted": abort.is_set(),
        "steady": len(times),
        "rps": round(len(times) / STEADY, 2),
        "errors": errors,
        "p50_ms": percentile(times, 0.5),
        "p95_ms": p95,
        "p99_ms": p99,
        "concurrent_http_peak": peak,
        "operations": Counter(r["operation"] for r in stable_rows),
        "status": Counter(r["status"] for r in stable_rows),
        "imports_submitted": len(jobs),
        "imports_incomplete": len(pending),
        "drain_seconds": round(time.monotonic() - drain, 3),
        "db_samples_active_locks_queue": utilization,
        "host_samples": resources,
        "host_peaks": {key: max(t[key] for t in resources) for key in resources[0]}
        if resources
        else {},
        "records": records,
    }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    parsed = urlparse(args.url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.port is None:
        parser.error("Use a separate loopback demo")
    url = args.url.rstrip("/") + "/api/v1/"
    data = {
        "budget": BUDGET,
        "warmup": WARMUP,
        "ramp": RAMP,
        "steady_seconds": STEADY,
        "runs": [],
    }
    run = int(time.time())
    for count in SESSIONS:
        record = await run_phase(url, count, run + count)
        data["runs"].append(record)
        args.out.write_text(json.dumps(data, indent=2))
        print(
            {
                k: v
                for k, v in record.items()
                if k not in ("records", "db_samples_active_locks_queue", "host_samples")
            },
            flush=True,
        )
        if record["aborted"]:
            break
    if len(data["runs"]) != len(SESSIONS) or not all(r["pass"] for r in data["runs"]):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
