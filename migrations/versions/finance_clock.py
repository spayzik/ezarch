"""Invalidate cached finance answers on a committed change to any input."""

from alembic import op

revision = "028"
down_revision = "027"

tables = (
    "costs",
    "expenses",
    "allocations",
    "licenses",
    "saving_proofs",
    "functions",
    "systems",
)


def invalidate_previous_epoch():
    # A previous installation could have used the same version numbers.
    # Scrub cached answers before returning to an older application as well.
    op.execute("""update jobs set status='cancelled',finished=now(),payload='{}',lease=null,
        result='{"error":"Версия данных изменилась. Повторите расчёт."}'
      where kind='assistant' and status in ('done','running','retry','queued')
        and (result->>'tool' in ('calculate_tco','license_review','compare_capabilities')
           or payload->'assistant'->>'requested_role' in ('director','finance')
           or payload->'assistant'->>'tool' in ('calculate_tco','license_review','compare_capabilities',''))""")


def upgrade():
    invalidate_previous_epoch()
    op.execute("""
    create table finance_clock(singleton boolean primary key default true check(singleton),
        version bigint not null default 1);
    insert into finance_clock default values;
    create function mark_finance_change() returns trigger language plpgsql as $$
    begin
        update finance_clock set version=version+1;
        return null;
    end $$;
    """)
    for table in tables:
        op.execute(f"""create trigger invalidate_finance after insert or update or delete or truncate
            on {table} for each statement execute function mark_finance_change()""")


def downgrade():
    invalidate_previous_epoch()
    for table in tables:
        op.execute(f"drop trigger invalidate_finance on {table}")
    op.execute("drop function mark_finance_change(); drop table finance_clock")
