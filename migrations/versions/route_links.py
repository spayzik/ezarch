from alembic import op

revision = "023"
down_revision = "022"


def upgrade():
    op.execute("""
    create table route_links(
      source text references sources,environment text,external_id text,
      flow text not null references flows,actor text not null,proposal integer not null references proposals,
      created timestamptz not null default now(),primary key(source,environment,external_id)
    );
    create index observed_route_key on proposals(source,environment,(evidence->'route'->>'flow'));
    """)
