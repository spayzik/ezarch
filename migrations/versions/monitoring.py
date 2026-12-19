from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute("""
 create table instances(id text,environment text,system text references systems,ttl int check(ttl>0),primary key(id,environment));
 create table incident(id serial primary key,instance text,environment text,occurred timestamptz,fact text,classification text,foreign key(instance,environment) references instances, unique(instance,environment,occurred));
 """)
