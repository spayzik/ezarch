from alembic import op

revision = "016"
down_revision = "015"


def upgrade():
    op.execute("""
    create table saved_views(
        id uuid primary key default gen_random_uuid(), owner_id text not null, title text not null,
        shared boolean not null,flow text references flows not null,layout jsonb not null,viewport jsonb not null,
        updated timestamptz not null default now(), unique(owner_id,title)
    );
    """)
