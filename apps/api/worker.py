import csv
import time

from fastapi import HTTPException

from .core import Jsonb, parse, tx, validate


def work():
    with tx() as c:
        j = c.execute("""update jobs set status='running',lease=now()+interval '60 seconds',attempt=attempt+1
  where id=(select id from jobs where status='queued' or (status='running' and lease<now())
  order by id limit 1 for update skip locked) returning *""").fetchone()
    if not j:
        return False
    try:
        if "assistant" in j["payload"]:
            from .assistant import run

            result = run(j["actor"], j["payload"]["assistant"])
        else:
            items = parse(**j["payload"])
            with tx() as c:
                base = c.execute("select rev from org for share").fetchone()["rev"]
                result = {"items": validate(c, items), "base": base}
        status = "done"
    except (HTTPException, ValueError, TypeError, csv.Error) as e:
        status = "failed"
        result = {
            "error": e.detail if isinstance(e, HTTPException) else "Ошибка обработки"
        }
    with tx() as c:
        c.execute(
            "update jobs set payload='{}',result=%s,status=%s where id=%s and attempt=%s",
            (Jsonb(result), status, j["id"], j["attempt"]),
        )
    return True


if __name__ == "__main__":
    while True:
        if not work():
            time.sleep(1)
