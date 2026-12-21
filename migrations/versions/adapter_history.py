"""Keep operational settings, projections of accepted snapshots and directory team IDs."""
from alembic import op

revision = "030"
down_revision = "029"


def upgrade():
    op.execute("""
    create table directory_groups(
      directory text not null, guid uuid not null, team text not null, members uuid[] not null,
      lead uuid, deputy uuid, observed timestamptz not null, primary key(directory,guid)
    );
    create table feed_settings(
      actor text primary key, seconds integer not null check(seconds between 30 and 604800),
      paused boolean not null, changed_by text not null, updated timestamptz not null default now()
    );
    create table feed_snapshots(
      id bigserial primary key, actor text not null, kind text not null, name text not null,
      environment text not null, mode text not null, version text not null, fingerprint text not null,
      observed timestamptz not null, loaded timestamptz not null default now(), summary jsonb not null,
      unique(actor,fingerprint)
    );
    create index feed_latest on feed_snapshots(actor,id desc);
    """)


def downgrade():
    op.execute("drop table feed_snapshots,feed_settings,directory_groups")
