"""A downgrade/re-upgrade must not restore stale financial answers."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from test_core import client, post
from test_portfolio_safety import setup_catalog

from apps.api.core import tx
from apps.api.db import engine
from apps.api.worker import claim, finish, process, work


def test_reinstalled_finance_clock_does_not_restore_stale_amount():
    assert os.environ["DB_NAME"] == engine.url.database == "ezarch_test"
    config = Config(str(Path.cwd() / "alembic.ini"))
    setup_catalog()

    def reinstall(previous=()):
        # This regression concerns migration 028 only and must never drop any
        # subsequent feature tables when the schema grows.
        with tx() as c:
            rev = c.execute("select version_num from alembic_version").fetchone()[
                "version_num"
            ]
        assert rev == "028", "Use an isolated 028 database for this migration case"
        command.downgrade(config, "027")
        try:
            if previous:
                with tx() as c:
                    rows = c.execute(
                        "select status,result,payload from jobs where id=any(%s)",
                        (list(previous),),
                    ).fetchall()
                    assert len(rows) == len(previous)
                    assert all(
                        r["status"] == "cancelled"
                        and not r["payload"]
                        and "facts" not in r["result"]
                        for r in rows
                    )
        finally:
            command.upgrade(config, "028")

    def ask():
        return post(
            "assistant", "director", {"tool": "calculate_tco", "query": "2026"}
        ).json()["id"]

    def result(job):
        response = client.get(f"/api/v1/jobs/{job}", headers={"X-Demo": "director"})
        response.raise_for_status()
        return response.json()

    reinstall()
    first = ask()
    assert work()
    assert "21000000" in result(first)["result"]["facts"][0][0]
    late = ask()
    claimed = claim()
    delayed = process(claimed)
    retry = ask()
    retry_job = claim()
    finish(retry_job, "retry", None, delay=600)
    queued = ask()
    with tx() as c:
        c.execute(
            "update costs set amount=amount+1 where system='ERP' and kind='plan' and period=2026"
        )
    assert result(first)["status"] == "cancelled"
    reinstall((first, late, retry, queued))
    finish(claimed, "done", delayed)
    for job in (first, late, retry, queued):
        answer = result(job)
        assert answer["status"] == "cancelled" and "facts" not in answer["result"]
    fresh = ask()
    assert work()
    assert "21000001" in result(fresh)["result"]["facts"][0][0]
