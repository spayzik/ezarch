from alembic import op

revision = "001"
down_revision = None


def upgrade():
    op.execute("""
 create table org(id int primary key check(id=1), name text, domain text, rev int default 0);
 create table systems(id text primary key, uid uuid unique default gen_random_uuid(), data jsonb not null);
 create table flows(id text primary key, uid uuid unique default gen_random_uuid(), data jsonb not null,
 sender text generated always as (data->>'sender') stored not null references systems,
 receiver text generated always as (data->>'receiver') stored not null references systems,
 reply text generated always as (nullif(data->>'reply_to','')) stored references flows deferrable initially deferred);
 create index on flows(sender);
 create index on flows(receiver);
 create table fields(id text primary key,data jsonb not null,
 flow text generated always as (data->>'flow_id') stored not null references flows,
 master text generated always as (data->>'master_id') stored not null references systems);
 create index on fields(flow);
 create table mapping(id text primary key,data jsonb not null,
 src text generated always as (data->>'source_field') stored not null references fields,
 dst text generated always as (data->>'target_field') stored not null references fields);
 create table changes(id serial primary key, base int, author text, body jsonb, status text default 'draft', votes text[] default '{}', rev int unique, created timestamptz default now());
 create table events(id serial primary key,actor text,action text,detail jsonb,created timestamptz default now());
 create table jobs(id serial primary key,actor text, payload jsonb, result jsonb,status text default 'queued',lease timestamptz,attempt int default 0);
 create table applied(actor text,key text,body jsonb,answer jsonb,primary key(actor,key));
 """)
