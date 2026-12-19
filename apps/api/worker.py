import csv
import logging
import time
from threading import Event, Thread

from fastapi import HTTPException
from psycopg import OperationalError
from sqlalchemy.exc import OperationalError as ConnectionFailure

from .core import Jsonb, parse, tx, validate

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
    if j["kind"] == "assistant":
        from .assistant import run
        from .identity import worker_actor

        return run(worker_actor(j["actor"]), j["payload"]["assistant"])
    items = parse(**j["payload"])
    with tx() as c:
        c.execute("set local statement_timeout='5s'")
        org = c.execute("select rev from org for share").fetchone()
        if not org:
            raise ValueError("Нет организации")
        return {"items": validate(c, items), "base": org["rev"]}


def finish(j, status, result):
    with tx() as c:
        c.execute(
            """update jobs set
           payload=case when %s then payload else '{}'::jsonb end,
           result=%s,status=%s,lease=null,
           available=now()+make_interval(secs=>%s),
           finished=case when %s then null else now() end
           where id=%s and attempt=%s and status='running' and lease>now()""",
            (
                status == "retry",
                Jsonb(result) if result else None,
                status,
                2 ** j["attempt"],
                status == "retry",
                j["id"],
                j["attempt"],
            ),
        )


def work():
    j = claim()
    if not j:
        return False
    stop = Event()
    thread = Thread(target=pulse, args=(j, stop), daemon=True)
    thread.start()
    try:
        result = process(j)
        status = "failed" if "error" in result else "done"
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
    finish(j, status, result)
    return True


if __name__ == "__main__":
    from .attestation import reconcile

    next_scan = 0.0
    while True:
        try:
            if time.monotonic() >= next_scan:
                with tx() as c:
                    reconcile(c)
                next_scan = time.monotonic() + 60
            if not work():
                time.sleep(1)
        except (OperationalError, ConnectionFailure):
            log.warning("База временно недоступна")
            time.sleep(3)
