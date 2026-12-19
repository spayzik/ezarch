from alembic import op

revision = "015"
down_revision = "014"


def upgrade():
    op.execute("""
    create table documents(
      id uuid primary key default gen_random_uuid(),system_id text not null references systems,
      title text not null,source text not null,body text not null,checksum text not null,
      revision int not null,actor text not null,created timestamptz not null default now(),
      content tsvector generated always as
        (setweight(to_tsvector('russian',title),'A') || to_tsvector('russian',body)) stored,
      unique(system_id,source,checksum)
    );
    create index documents_search on documents using gin(content);
    create index documents_system on documents(system_id,created);
    """)
