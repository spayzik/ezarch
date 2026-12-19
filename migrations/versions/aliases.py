from alembic import op

revision = "012"
down_revision = "011"


def upgrade():
    op.execute("""
    create table aliases(
      id text primary key,
      data jsonb not null,
      system_id text generated always as (data->>'system_id') stored not null references systems,
      source text generated always as (data->>'source') stored not null,
      environment text generated always as (data->>'environment') stored not null,
      alias text generated always as (data->>'alias') stored not null,
      unique(source,environment,alias)
    );
    create index aliases_system on aliases(system_id);
    alter table proposals add column environment text;
    """)
