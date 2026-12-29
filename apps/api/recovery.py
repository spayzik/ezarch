"""Reconcile a quarantined restored copy against a stopped authoritative database.

The operator, not this CLI, controls routing. Never copies credentials through
stdout or tries to merge divergent business records. A mismatch requires a new
trusted snapshot or an independently approved recovery plan.
"""
import argparse
import hashlib
import json
import os
import re
import time

import psycopg
from psycopg import sql

VOLATILE = {"restore_hold", "web_sessions", "pending_downloads"}
STRUCTURE = {
    "columns": """select table_name,column_name,ordinal_position,data_type,is_nullable,column_default
      from information_schema.columns where table_schema='public' order by 1,3""",
    "constraints": """select conrelid::regclass::text,conname,convalidated,pg_get_constraintdef(oid)
      from pg_constraint where connamespace='public'::regnamespace order by 1,2""",
    "indexes": """select tablename,indexname,indexdef from pg_indexes where schemaname='public' order by 1,2""",
    "triggers": """select tgrelid::regclass::text,tgname,tgenabled,pg_get_triggerdef(oid)
      from pg_trigger where not tgisinternal and tgrelid in
      (select oid from pg_class where relnamespace='public'::regnamespace) order by 1,2""",
    "views": """select viewname,definition from pg_views where schemaname='public' order by 1""",
    "functions": """select proname,pg_get_functiondef(oid) from pg_proc
      where pronamespace='public'::regnamespace and prokind in ('f','p') order by 1,2""",
}


def connect(database,port):
    return psycopg.connect(host=os.getenv("DB_HOST","127.0.0.1"),port=port,
        dbname=database,user="postgres",password=os.environ["DB_PASSWORD"],
        connect_timeout=5,options="-c timezone=UTC -c lock_timeout=5000")


def fingerprint(conn, source):
    if conn.execute("select exists(select from restore_hold)").fetchone()[0]==source:
        raise RuntimeError("Нужны рабочий источник и изолированная копия")
    if not source and conn.execute(
        "select 1 from web_sessions union all select 1 from pending_downloads limit 1"
    ).fetchone():
        raise RuntimeError("Сеансы копии не закрыты")
    rows=conn.execute("""select relname,relkind from pg_class
       where relnamespace='public'::regnamespace and relkind in ('r','p','S') order by relname""").fetchall()
    result={"schema/"+name:conn.execute(statement).fetchall() for name,statement in STRUCTURE.items()}
    for name,kind in rows:
        ident=sql.Identifier(name)
        if kind=="S":
            if name!="job_log_id_seq":
                result["sequence/"+name]=conn.execute(sql.SQL("select last_value,is_called from {}").format(ident)).fetchone()
            continue
        if name in VOLATILE:continue
        # Session revocation intentionally cancels assistant jobs and adds log
        # records. Preserve the comparison for import/poll business jobs.
        where={"jobs":"where kind<>'assistant'",
            "job_log":"where not exists(select from jobs j where j.id=t.job and j.kind='assistant')"}.get(name,"")
        # A C-collation order makes this stable across server locales.
        query=sql.SQL('select to_jsonb(t)::text from {} t {} order by to_jsonb(t)::text collate "C"').format(ident,sql.SQL(where))
        checksum=hashlib.sha256()
        with conn.cursor(name="restore_rows") as cursor:
            cursor.execute(query)
            for (value,) in cursor:
                checksum.update(value.encode("utf8")+b"\n")
        result[name]=checksum.digest()
    return result


def compare(copy,copy_port=None,release=False):
    source=os.getenv("DB_NAME","ezarch")
    port=int(os.getenv("DB_PORT","55432"))
    dest=copy_port or port
    if not re.fullmatch(r"[a-z0-9_]{1,63}",copy) or (dest==port and copy==source):
        raise ValueError("Укажите отдельную восстановленную базу")
    started=time.monotonic()
    with connect(source,port) as primary, connect(copy,dest) as replica:
        # Fence writes through the final release decision. Never apply
        # updates to the source connection.
        for conn in (primary,replica):
            relations=conn.execute("""select relname from pg_class
                where relnamespace='public'::regnamespace and relkind in ('r','p') order by relname""").fetchall()
            conn.execute(sql.SQL("lock table {} in share mode").format(
                sql.SQL(",").join(sql.Identifier(t[0]) for t in relations)))
        left=fingerprint(primary,True)
        right=fingerprint(replica,False)
        differences=sorted(k for k in left.keys()|right.keys() if left.get(k)!=right.get(k))
        if not differences and release:
            replica.execute("delete from restore_hold")
    return {"match":not differences,"released":not differences and release,"differences":differences,
            "seconds":round(time.monotonic()-started,3)}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--copy",required=True)
    parser.add_argument("--port",type=int)
    parser.add_argument("--release",action="store_true")
    args=parser.parse_args()
    report=compare(args.copy,args.port,args.release)
    print(json.dumps(report))
    raise SystemExit(0 if report["match"] else 1)
