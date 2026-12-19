from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("""
 create table sources(name text primary key, checkpoint text not null, observed timestamptz not null, synced timestamptz default now());
 create table proposals(id serial primary key, fingerprint text unique, source text references sources, observed timestamptz, evidence jsonb, status text default 'pending', note text, actor text, change_id int references changes);
 create table directory(directory text, guid uuid, account text, enabled boolean,primary key(directory,guid));
 """)
