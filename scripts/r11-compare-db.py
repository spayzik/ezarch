"""Compare complete logical values, constraints, indexes and sequences after restore."""

import argparse
import hashlib
import json
import os
import time

import psycopg
from psycopg import sql

SCHEMA = """
select c.relname,a.attname,format_type(a.atttypid,a.atttypmod) data_type,
       a.attnotnull,a.attidentity,a.attgenerated,
       pg_get_expr(d.adbin,d.adrelid) expression
from pg_attribute a join pg_class c on c.oid=a.attrelid
join pg_namespace n on n.oid=c.relnamespace
left join pg_attrdef d on (d.adrelid,d.adnum)=(a.attrelid,a.attnum)
where n.nspname='public' and c.relkind in ('r','p') and a.attnum>0 and not a.attisdropped
order by c.relname,a.attnum
"""
STRUCTURE = {
    "columns": SCHEMA,
    "constraints": """select c.relname,k.conname,k.convalidated,pg_get_constraintdef(k.oid)
        from pg_constraint k join pg_class c on c.oid=k.conrelid join pg_namespace n on n.oid=c.relnamespace
        where n.nspname='public' order by c.relname,k.conname""",
    "indexes": """select tablename,indexname,indexdef from pg_indexes where schemaname='public' order by 1,2""",
    "triggers": """select c.relname,t.tgname,t.tgenabled,pg_get_triggerdef(t.oid)
        from pg_trigger t join pg_class c on c.oid=t.tgrelid join pg_namespace n on n.oid=c.relnamespace
        where n.nspname='public' and not t.tgisinternal order by c.relname,t.tgname""",
    "routines": """select p.proname,pg_get_functiondef(p.oid)
        from pg_proc p join pg_namespace n on n.oid=p.pronamespace
        where n.nspname='public' and p.prokind in ('f','p') order by 1,2""",
}


def snapshot(database):
    with psycopg.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=os.getenv("DB_PORT", "55432"),
        user="postgres",
        password=os.environ["DB_PASSWORD"],
        dbname=database,
        options="-c timezone=UTC",
    ) as conn:
        conn.execute("set transaction isolation level repeatable read read only")
        kinds = conn.execute("""select c.relname,c.relkind from pg_class c
        join pg_namespace n on n.oid=c.relnamespace
        where n.nspname='public' and c.relkind in ('r','p','S') order by 1""").fetchall()
        tables, sequences, structure = {}, {}, {}
        for name, kind in kinds:
            identifier = sql.Identifier("public", name)
            if kind == "S":
                sequences[name] = conn.execute(
                    sql.SQL("select last_value,is_called from {}").format(identifier)
                ).fetchone()
                continue
            digest = hashlib.sha256()
            count = 0
            with conn.cursor(name="restore_comparison") as cur:
                cur.execute(
                    sql.SQL("""
                    select to_jsonb(t)::text as value from {} t order by to_jsonb(t)::text collate "C"
                """).format(identifier)
                )
                for (value,) in cur:
                    digest.update(value.encode("utf-8") + b"\n")
                    count += 1
            tables[name] = {"rows": count, "sha256": digest.hexdigest()}
        for name, statement in STRUCTURE.items():
            rows = conn.execute(statement).fetchall()
            structure[name] = {
                "rows": len(rows),
                "sha256": hashlib.sha256(
                    json.dumps(rows, ensure_ascii=False).encode()
                ).hexdigest(),
            }
        version = conn.execute("select version_num from alembic_version").fetchall()
    return {
        "tables": tables,
        "sequences": sequences,
        "structure": structure,
        "migration": version,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("restored")
    args = parser.parse_args()
    if args.source == args.restored:
        parser.error("Use two distinct databases")
    start = time.monotonic()
    src = snapshot(args.source)
    dst = snapshot(args.restored)
    differences = {
        part: sorted(set(src[part]) | set(dst[part]))
        for part in ("tables", "sequences", "structure")
        if src[part] != dst[part]
    }
    for part in list(differences):
        differences[part] = [
            k for k in differences[part] if src[part].get(k) != dst[part].get(k)
        ]
    if src["migration"] != dst["migration"]:
        differences["migration"] = [src["migration"], dst["migration"]]
    print(
        json.dumps(
            {
                "pass": not differences,
                "diff": differences,
                "source": src,
                "compare_seconds": round(time.monotonic() - start, 3),
            },
            indent=2,
        )
    )
    if differences:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
