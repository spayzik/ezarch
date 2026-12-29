import csv
import logging
import signal
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from threading import Event, Thread

import httpx
from fastapi import HTTPException
from psycopg import OperationalError
from sqlalchemy.exc import OperationalError as ConnectionFailure

from .core import Jsonb, tx

MAX_ATTEMPTS = 3
log = logging.getLogger(__name__)


def claim():
    with tx() as c:
        c.execute(
            """update jobs set status='failed',finished=now(),lease=null,payload='{}',result=%s
        where status='running' and lease<now() and attempt>=%s""",
            (Jsonb({"error": "Исчерпаны попытки выполнения"}), MAX_ATTEMPTS),
        )
        return c.execute(
            """update jobs set status='running',heartbeat=now(),lease=now()+interval '60 seconds',attempt=attempt+1
        where id=(select id from jobs where
          (status in ('queued','retry') and available<=now()) or
          (status='running' and lease<now() and attempt<%s)
          order by available,id limit 1 for update skip locked) returning *""",
            (MAX_ATTEMPTS,),
        ).fetchone()


def pulse(j, stop):
    while not stop.wait(15):
        try:
            with tx() as c:
                c.execute(
                    """update jobs set heartbeat=now(),lease=now()+interval '60 seconds'
                  where id=%s and attempt=%s and status='running' and lease>now()""",
                    (j["id"], j["attempt"]),
                )
                if not c.rowcount:
                    return
        except (OperationalError, ConnectionFailure):
            log.warning("Не удалось продлить задание %s", j["id"])


def process(j):
    if j["kind"] == "poll":
        from .feeds import process as poll

        return poll(j, complete)
    if j["kind"] == "assistant":
        from .assistant import run
        from .identity import worker_actor

        return run(worker_actor(j["actor"]), j["payload"]["assistant"])
    from .imports import extract, preview

    parsed = extract(**j["payload"])
    with tx() as c:
        c.execute("set local statement_timeout='5s'")
        return preview(c, parsed)


def finish(j, status, result, delay=0):
    with tx() as c:
        complete(c, j, status, result, delay)


def complete(c, j, status, result, delay=0):
    if (
        j.get("issued_sid")
        and not c.execute(
            """select 1 from web_sessions s join principals p on p.id=s.principal
        where s.sid=%s and s.expires>clock_timestamp() and p.enabled and p.id::text=%s for share""",
            (j["issued_sid"], j["actor"]),
        ).fetchone()
    ):
        status = "cancelled"
        result = {"error": "Сеанс завершён"}
    if j["kind"] == "poll" and j["payload"].get("check"):
        result = {**(result or {}), "check": True}
    if j["kind"] == "poll" and j["payload"].get("preview"):
        result = {**(result or {}), "preview_only": True}
    c.execute(
        """update jobs set
           payload=case when %s then payload else '{}'::jsonb end,
           result=%s,status=%s,lease=null,
           available=now()+make_interval(secs=>%s),
           finished=case when %s then null else now() end
           where id=%s and attempt=%s and status='running' and lease>clock_timestamp()""",
        (
            status == "retry",
            Jsonb(result) if result else None,
            status,
            max(delay, 2 ** j["attempt"]),
            status == "retry",
            j["id"],
            j["attempt"],
        ),
    )

    return c.rowcount == 1


def retry_after(value):
    """Bound a server-requested delay to one day. Never log the response body."""
    if not value:
        return 0
    try:
        delay = (
            int(value)
            if value.isdecimal()
            else (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()
        )
        return int(max(0, min(delay, 86400)))
    except (TypeError, OverflowError, ValueError):
        return 0


def work():
    j = claim()
    if not j:
        return False
    stop = Event()
    thread = Thread(target=pulse, args=(j, stop), daemon=True)
    thread.start()
    delay = 0
    try:
        result = process(j)
        if j["kind"] == "poll":
            return True
        status = "failed" if "error" in result else "done"
    except httpx.HTTPError as e:
        status = "retry" if j["attempt"] < MAX_ATTEMPTS else "failed"
        reason = "Источник недоступен"
        if isinstance(e, httpx.HTTPStatusError):
            reason = f"Ошибка источника · HTTP {e.response.status_code}"
            delay = retry_after(e.response.headers.get("Retry-After"))
        elif isinstance(e, httpx.TimeoutException):
            reason = "Истекло время ожидания источника"
        result = {"error": reason}
    except (HTTPException, ValueError, TypeError, csv.Error) as e:
        status = "failed"
        result = {
            "error": e.detail if isinstance(e, HTTPException) else "Ошибка обработки"
        }
    except Exception as error:  # noqa: BLE001 - isolate a failed job and bound retries
        log.warning("Задание %s: %s", j["id"], type(error).__name__)
        status = "retry" if j["attempt"] < MAX_ATTEMPTS else "failed"
        result = (
            None if status == "retry" else {"error": "Исчерпаны попытки выполнения"}
        )
    finally:
        stop.set()
        thread.join(timeout=1)
    finish(j, status, result, delay)
    return True


def serve():
    from .attestation import reconcile
    from .feeds import tick
    from .identity import check_restored

    check_restored(apply_policy=False)
    stopping = False

    def stop_after_current_job(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop_after_current_job)
    signal.signal(signal.SIGINT, stop_after_current_job)
    next_scan = 0.0
    while not stopping:
        try:
            if time.monotonic() >= next_scan:
                with tx() as c:
                    c.execute(
                        "delete from pending_downloads where valid_until<=clock_timestamp()"
                    )
                    reconcile(c)
                next_scan = time.monotonic() + 60
            tick()
            if not stopping and not work():
                time.sleep(1)
        except (OperationalError, ConnectionFailure):
            log.warning("База временно недоступна")
            time.sleep(3)


if __name__ == "__main__":
    serve()
