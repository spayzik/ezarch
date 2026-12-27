"""Verify transactional rollback of an interrupted migration in a disposable R12 DB."""

import json
import os
import re
import subprocess
import sys
import time
from uuid import uuid4

from apps.api.core import tx


def schema():
    with tx() as c:
        return c.execute("""
            select version_num,
            to_regclass('public.expense_contract_allocations') is not null contract_allocations,
            exists(select 1 from information_schema.columns
            where table_schema='public' and table_name='expenses' and column_name='billing_start') billing_column
            from alembic_version
        """).fetchone()


def main():
    if (
        not re.fullmatch(
            r"ezarch_r12_interrupt(?:_[a-z0-9]+)?", os.getenv("DB_NAME", "")
        )
        or os.getenv("DB_HOST") != "127.0.0.1"
    ):
        raise SystemExit("Use a dedicated local ezarch_r12_interrupt on revision 035")
    old = schema()
    assert old == {
        "version_num": "035",
        "contract_allocations": False,
        "billing_column": False,
    }
    command = [sys.executable, "-m", "alembic", "upgrade", "head"]
    tag = "r12-migration-" + uuid4().hex
    start = time.monotonic()
    with tx() as blocker:
        blocker.execute("lock table allocations in access exclusive mode")
        child = subprocess.Popen(command, env={**os.environ, "PGAPPNAME": tag})
        try:
            until = time.monotonic() + 180
            while time.monotonic() < until:
                with tx() as observer:
                    waiting = observer.execute(
                        """select 1 from pg_stat_activity where application_name=%s
                        and datname=current_database() and wait_event_type='Lock'
                        and strpos(query, 'alter table expenses')>0""",
                        (tag,),
                    ).fetchone()
                if waiting:
                    break
                if child.poll() is not None:
                    raise RuntimeError("Migration exited before its controlled wait")
                time.sleep(0.25)
            else:
                raise TimeoutError("The migration did not reach the controlled lock")
        finally:
            if child.poll() is None:
                child.terminate()
            child.wait(timeout=20)
    assert child.returncode != 0
    assert schema() == old
    subprocess.run(command, check=True, timeout=180)
    new = schema()
    assert new == {
        "version_num": "041",
        "contract_allocations": True,
        "billing_column": True,
    }
    print(
        json.dumps(
            {
                "pass": True,
                "interrupted_exit": child.returncode,
                "after_abort": old,
                "after_retry": new,
                "seconds": time.monotonic() - start,
            }
        )
    )


if __name__ == "__main__":
    main()
