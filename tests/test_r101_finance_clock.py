"""A downgrade/re-upgrade must not restore stale financial answers."""

import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import event
from sqlalchemy.schema import CreateSchema, DropSchema
from test_core import client, post
from test_portfolio_safety import setup_catalog

from apps.api.core import tx
from apps.api.db import engine
from apps.api.worker import claim, finish, process, work


@pytest.fixture
def isolated_schema():
    if (
        os.environ.get("DB_NAME") != "ezarch_test"
        or engine.url.database != "ezarch_test"
    ):
        raise RuntimeError("Only a dedicated ezarch_test database is supported")
    name = "qa_clock_" + uuid4().hex

    # Fresh connections (NullPool) must never fall back to the public schema.
    def bind(_dialect, _record, _args, params):
        params["options"] = params.get("options", "") + " -c search_path=" + name

    with engine.begin() as conn:
        conn.execute(CreateSchema(name))
    event.listen(engine, "do_connect", bind)
    try:
        verify_schema(name)
        yield name
    finally:
        event.remove(engine, "do_connect", bind)
        with engine.begin() as conn:
            conn.execute(DropSchema(name, cascade=True))


def verify_schema(name):
    with tx() as c:
        row = c.execute(
            "select current_database() db,current_schema() ns,current_schemas(false) path"
        ).fetchone()
    if row != {"db": "ezarch_test", "ns": name, "path": [name]}:
        raise RuntimeError("Refusing to change a nonisolated schema")


def test_reinstalled_finance_clock_does_not_restore_stale_amount(isolated_schema):
    config = Config(str(Path.cwd() / "alembic.ini"))
    head = ScriptDirectory.from_config(config).get_current_head()
    command.upgrade(config, head)
    setup_catalog()

    def reinstall(previous=()):
        # Only the disposable schema belongs to this test. Never downgrade public.
        verify_schema(isolated_schema)
        with tx() as c:
            assert (
                c.execute("select version_num from alembic_version").fetchone()[
                    "version_num"
                ]
                == head
            )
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
            command.upgrade(config, head)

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
