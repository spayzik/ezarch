"""Track the provenance and reversal chain of published alias decisions."""

from alembic import op

revision = "032"
down_revision = "031"


def upgrade():
    op.execute("""
    create table alias_decisions(
      id bigserial primary key,
      source text not null, environment text not null, alias text not null,
      operation text not null check(operation in ('bind','remove','restore')),
      record jsonb not null, revision integer not null,
      reference bigint unique references alias_decisions,
      change_id integer references changes, actor text, reason text,
      recorded timestamptz not null default now()
    );
    create index alias_decisions_scope on alias_decisions(source,environment,alias,id desc);
    insert into alias_decisions(source,environment,alias,operation,record,revision,
                                change_id,actor,reason,recorded)
    select a.source,a.environment,a.alias,'bind',a.data,coalesce(ch.rev,o.rev),
        ch.id,ch.author,'Привязка до миграции 032',coalesce(ch.published_at,now())
    from aliases a cross join org o
    left join lateral (select * from changes where rev is not null and
       body @> jsonb_build_array(jsonb_build_array('aliases',a.data)) order by rev desc limit 1) ch on true;
    """)


def downgrade():
    op.execute("drop table alias_decisions")
