"""Private finance snapshots and versioned incident evidence."""

from alembic import op

revision = "031"
down_revision = "030"


def upgrade():
    op.execute("""
        create table assistant_snapshots (
          id uuid primary key default gen_random_uuid(),
          actor text not null, role text not null check(role in ('finance','director')),
          domains text[], systems text[] not null,
          finance_version bigint not null, revision integer not null,
          recorded timestamptz not null default now(), evidence jsonb not null
        );
        create function protect_snapshot() returns trigger language plpgsql as $$
        begin
            raise exception 'Append-only evidence';
        end $$;
        create trigger immutable_finance_snapshot before update on assistant_snapshots
           for each row execute function protect_snapshot();
        create table incident_evidence(
            event_id integer primary key references incident on delete cascade,
            revision integer not null,source text not null,up smallint check(up in (0,1)),
            snapshot jsonb not null,actor text not null,recorded timestamptz not null default now()
        );
    """)


def downgrade():
    op.execute("""
        drop table incident_evidence;
        drop table assistant_snapshots;
        drop function protect_snapshot();
    """)
