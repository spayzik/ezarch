import json
from hashlib import sha256

from .core import Jsonb, require, who


def enqueue(c, actor, kind, payload, key):
    sid = getattr(actor, "sid", None) if kind == "assistant" else None
    if sid:
        require(
            c.execute(
                "select 1 from web_sessions where sid=%s and expires>now() for share",
                (sid,),
            ).fetchone(),
            "Сеанс завершён",
            401,
        )
    actor = who(actor)
    digest = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    require(not key or len(key) <= 128, "Слишком длинный ключ", 422)
    row = c.execute(
        """insert into jobs(actor,kind,payload,request_key,fingerprint,issued_sid)
        values(%s,%s,%s,%s,%s,%s) on conflict(actor,kind,request_key) do nothing returning id""",
        (actor, kind, Jsonb(payload), key or None, digest, sid),
    ).fetchone()
    if row:
        return row
    saved = c.execute(
        "select id,fingerprint from jobs where actor=%s and kind=%s and request_key=%s",
        (actor, kind, key),
    ).fetchone()
    require(saved["fingerprint"] == digest, "Ключ использован с другим содержимым", 409)
    return {"id": saved["id"]}


def register(api, User, DB):
    @api.get("/jobs")
    def list_jobs(kind: str = "import", before: int = 2147483647, user=User, c=DB):
        return c.execute(
            """select id,kind,status,attempt,created,finished,heartbeat,available
           from jobs where actor=%s and kind=%s and id<%s order by id desc limit 25""",
            (who(user), kind, before),
        ).fetchall()

    @api.get("/jobs/{id}/log")
    def log(id: int, user=User, c=DB):
        return c.execute(
            """select l.status,l.attempt,l.created from jobs j join job_log l on j.id=l.job
                           where j.id=%s and j.actor=%s order by l.id""",
            (id, who(user)),
        ).fetchall()

    @api.post("/jobs/{id}/cancel")
    def cancel(id: int, user=User, c=DB):
        row = c.execute(
            """update jobs set status='cancelled',finished=now(),payload='{}',lease=null,result=%s
           where actor=%s and id=%s and (status in ('queued','retry') or (status='running' and (kind='import' or (kind='assistant' and payload->'assistant'->>'tool'<>'propose_change'))))
           returning status""",
            (Jsonb({"error": "Задание отменено"}), who(user), id),
        ).fetchone()
        require(row, "Задание недоступно для отмены", 409)
        return row
