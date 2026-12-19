"""Upgrade an isolated copy of the previous schema and check an existing published entity."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from apps.api.db import engine


def main():
    if (
        os.getenv("DB_NAME") != "ezarch_upgrade_test"
        or engine.url.database != "ezarch_upgrade_test"
    ):
        raise RuntimeError("Only a dedicated ezarch_upgrade_test database is supported")
    config = Config(str(Path.cwd() / "alembic.ini"))
    scripts = ScriptDirectory.from_config(config)
    latest = scripts.get_revision("head")
    previous = latest.down_revision
    with engine.connect() as c:
        if c.scalar(text("select to_regclass('public.org')")):
            raise RuntimeError("Provide a new empty database")
    command.upgrade(config, previous)
    with engine.begin() as c:
        c.execute(
            text("insert into org(id,name,domain,rev) values(1,'Проверка','Демо',1)")
        )
        c.execute(
            text("""insert into systems(id,data) values('UP-1',jsonb_build_object(
            'external_id','UP-1','name','Проверка','domain','Демо','purpose','Тест','owner_group','demo'))""")
        )
        uid = c.scalar(text("select uid from systems where id='UP-1'"))
        c.execute(
            text("""insert into changes(base,author,body,status,votes,rev)
            select 0,'analyst',jsonb_build_array(jsonb_build_array('systems',data)),'published',array['sender','receiver'],1 from systems where id='UP-1'""")
        )
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    with engine.connect() as c:
        assert (
            c.scalar(text("select version_num from alembic_version")) == latest.revision
        )
        assert c.scalar(text("select rev from org")) == 1
        assert c.scalar(text("select uid from systems where id='UP-1'")) == uid
        assert (
            c.scalar(text("select body->0->1->>'name' from changes where rev=1"))
            == "Проверка"
        )
    print(f"PASS {previous} → {latest.revision} · UUID and history retained")


if __name__ == "__main__":
    main()
