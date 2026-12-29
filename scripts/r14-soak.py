"""Loopback endurance test. Only use a dedicated synthetic ezarch_r14_soak database.

DB_HOST=127.0.0.1 DB_NAME=ezarch_r14_soak EZ_DEMO=1 EZ_DATASET=enterprise
Export the above and DB_PORT, DB_PASSWORD and PYTHONPATH=. after creating an empty DB.
python -m alembic upgrade head && python -m apps.api.seed
python scripts/r14-soak.py /tmp/results.json --seconds 540
"""

import argparse
import hashlib
import json
import multiprocessing
import os
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psycopg


def launch(role, calls, port):
    from sqlalchemy import event

    from apps.api.db import engine

    class CountingCursor(psycopg.Cursor):
        def execute(self, *args, **kwargs):
            with calls.get_lock():
                calls.value += 1
            return super().execute(*args, **kwargs)

    @event.listens_for(engine, "connect")
    def count(conn, _):
        conn.cursor_factory = CountingCursor

    if role == "api":
        import uvicorn

        uvicorn.run("apps.api.main:app", host="127.0.0.1", port=port, access_log=False)
    else:
        from apps.api.worker import serve

        serve()


def read_metrics(p):
    stat = Path("/proc", str(p.pid), "stat").read_text().split()
    return {
        "cpu_s": round((int(stat[13]) + int(stat[14])) / os.sysconf("SC_CLK_TCK"), 3),
        "rss_kib": int(stat[23]) * os.sysconf("SC_PAGE_SIZE") // 1024,
    }


def stop(p):
    if p.is_alive():
        p.terminate()
    p.join(30)
    assert not p.is_alive()
    assert p.exitcode in (0, -15), p.exitcode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--seconds", type=int, default=540)
    parser.add_argument("--port", type=int, default=57065)
    a = parser.parse_args()
    env = os.environ
    if (
        env.get("DB_HOST") != "127.0.0.1"
        or env.get("DB_NAME") != "ezarch_r14_soak"
        or env.get("EZ_DEMO") != "1"
        or env.get("EZ_DATASET") != "enterprise"
        or not 90 <= a.seconds <= 3600
        or a.out.exists()
    ):
        parser.error("Use a new report and an isolated enterprise Demo DB (90–3600 s).")
    for key in ["LLM_URL", "LLM_MODEL", "GRAFANA_URL", "PROMETHEUS_URL", "OIDC_ISSUER"]:
        env.pop(key, None)
    env["EZ_FEEDS"] = "[]"
    ctx = multiprocessing.get_context("spawn")
    sql = ctx.Value("q", 0)

    def start(role):
        p = ctx.Process(target=launch, args=(role, sql, a.port))
        p.start()
        return p

    records = []
    timings = []
    body = {
        "files": {"systems.csv": Path("fixtures/enterprise/systems.csv").read_text()},
        "namespace": "demo-register",
    }
    report = {
        "sha": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "planned_seconds": a.seconds,
        "measurements": records,
        "http_ms": timings,
        "sql_scope": "application psycopg Cursor.execute calls via SQLAlchemy, excludes probe, executemany and raw connection calls",
        "cpu_scope": "process user + system CPU seconds, restarts reset worker counters",
        "errors": [],
        "restart": None,
        "imports": 0,
        "searches": 0,
        "passed": False,
    }
    conn = psycopg.connect(
        host=env["DB_HOST"],
        port=env["DB_PORT"],
        user="postgres",
        password=env["DB_PASSWORD"],
        dbname=env["DB_NAME"],
        autocommit=True,
    )

    def metrics():
        row = conn.execute("""select pg_database_size(current_database()),deadlocks,numbackends,
            (select count(*) from pg_locks where database=datid and not granted),
            (select count(*) from jobs where status in ('running','queued','retry')),
            (select count(*) from jobs where status='failed'),
            (select count(*) from jobs where status='done')
            from pg_stat_database where datname=current_database()""").fetchone()
        return dict(
            zip(
                [
                    "db_bytes",
                    "deadlocks",
                    "connections",
                    "waiting_locks",
                    "pending",
                    "failed",
                    "done",
                ],
                row,
            )
        )

    report["initial"] = metrics()
    assert not report["initial"]["pending"]
    api = start("api")
    worker = start("worker")
    begin = time.monotonic()

    def elapsed():
        return round(time.monotonic() - begin, 3)

    def save():
        report["elapsed_s"] = elapsed()
        temp = a.out.with_suffix(".partial")
        temp.write_text(json.dumps(report, ensure_ascii=False))
        temp.replace(a.out)

    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{a.port}",
            headers={"X-Demo": "analyst"},
            timeout=30,
            trust_env=False,
        ) as c:
            while elapsed() < 90:
                assert api.is_alive() and worker.is_alive()
                try:
                    if c.get("/api/v1/ready").is_success:
                        break
                except httpx.ConnectError:
                    pass
                time.sleep(0.5)
            else:
                raise TimeoutError("startup")
            assert c.get("/auth/session").json() == {"demo": True}

            def req(path, data=None, key=None):
                t = time.monotonic()
                r = c.request(
                    "GET" if data is None else "POST",
                    "/api/v1/" + path,
                    json=data,
                    headers={"Idempotency-Key": key} if key else {},
                )
                timings.append(
                    [
                        path.split("/")[0],
                        round((time.monotonic() - t) * 1000, 2),
                        r.status_code,
                    ]
                )
                return r.raise_for_status().json()

            org = req("state")["org"]
            assert org["dataset"] == "enterprise" and org["rev"] == 1
            begin = time.monotonic()
            report["started"] = datetime.now(UTC).isoformat()
            while elapsed() < a.seconds:
                t = elapsed()
                assert api.is_alive() and worker.is_alive()
                assert req("state")["org"] == org
                do_restart = report["restart"] is None and t >= a.seconds / 2
                if do_restart:
                    report["restart"] = {"before": read_metrics(worker), "at": t}
                    stop(worker)
                use_import = do_restart or len(records) % 3 == 0
                kind = "imports" if use_import else "assistant"
                payload = (
                    body
                    if use_import
                    else {"query": "ERP", "tool": "search_catalog", "routing": "local"}
                )
                key = f"soak-{time.time_ns()}"
                job = req(kind, payload, key)["id"]
                assert req(kind, payload, key)["id"] == job
                sample = {"at": t, "job": job, "kind": kind, "submitted": metrics()}
                if do_restart:
                    assert req(f"jobs/{job}")["status"] == "queued"
                    worker = start("worker")
                while elapsed() - t < 70:
                    row = req(f"jobs/{job}")
                    if row["status"] == "done":
                        parsed = row["result"]
                        if use_import:
                            assert (
                                not parsed["errors"]
                                and not parsed["items"]
                                and parsed["base"] == 1
                            )
                            report["imports"] += 1
                        else:
                            assert parsed["facts"] and parsed["routing"] == "explicit"
                            report["searches"] += 1
                        break
                    assert row["status"] in ("running", "queued", "retry")
                    time.sleep(0.4)
                else:
                    raise TimeoutError("job")
                if do_restart:
                    assert req(kind, payload, key)["id"] == job
                    report["restart"]["resumed_s"] = round(elapsed() - t, 3)
                sample.update(
                    cpu_api=read_metrics(api),
                    cpu_worker=read_metrics(worker),
                    sql=sql.value,
                    job_s=round(elapsed() - t, 3),
                )
                records.append(sample)
                save()
                time.sleep(max(0, min(a.seconds - elapsed(), t + 5 - elapsed())))
            report["final"] = metrics()
            end = report["final"]
            assert not end["pending"] and end["failed"] == report["initial"]["failed"]
            assert end["done"] - report["initial"]["done"] == len(records)
            assert (
                report["imports"] >= 2
                and report["searches"]
                and report["restart"]["resumed_s"]
            )
            assert sql.value > len(records)
            report["passed"] = True
    except Exception as e:
        report["errors"].append(type(e).__name__)
        raise
    finally:
        save()
        conn.close()
        stop(worker)
        stop(api)


if __name__ == "__main__":
    main()
