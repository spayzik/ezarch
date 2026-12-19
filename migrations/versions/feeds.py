from alembic import op

revision = "025"
down_revision = "024"


def upgrade():
    op.execute("""
    alter table jobs drop constraint jobs_kind_check,
      add constraint jobs_kind_check check(kind in ('import','assistant','legacy','poll'));
    create table call_samples(
      source text,environment text,external_id text,observed timestamptz,loaded timestamptz default now(),
      fingerprint text not null, sender text not null, receiver text not null, calls bigint not null,
      primary key(source,environment,external_id,observed,fingerprint));
    create unique index one_poll on jobs(actor) where kind='poll' and status in ('queued','retry','running');
    create index poll_history on jobs(actor,id desc) where kind='poll';
    """)


def downgrade():
    op.execute("""
    drop table call_samples;
    drop index one_poll;
    drop index poll_history;
    update jobs set kind='legacy' where kind='poll';
    alter table jobs drop constraint jobs_kind_check,
      add constraint jobs_kind_check check(kind in ('import','assistant','legacy'));
    """)
