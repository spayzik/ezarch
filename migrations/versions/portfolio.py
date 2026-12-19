from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.execute("""
 create table costs(system text references systems,period int,kind text,amount numeric(18,2) not null check(amount>=0),source text,primary key(system,period,kind));
 create table licenses(system text references systems,contract text primary key,terms jsonb);
 create table functions(system text references systems,capability text,primary key(system,capability));
 create table scenarios(id serial primary key,base int,actor text,plan jsonb,created timestamptz default now());
 """)
