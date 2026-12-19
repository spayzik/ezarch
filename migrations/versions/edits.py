from alembic import op

revision = "021"
down_revision = "020"


def upgrade():
    op.execute("""
    alter table changes add column edit_no int not null default 1,add column baseline jsonb;
    create table change_history(
        change_id int references changes,edit_no int,actor text not null,base int,status text not null,
        prior_body jsonb not null,prior_votes text[] not null,prior_digest text,reason text not null,
        created timestamptz not null default now(),primary key(change_id,edit_no)
    );
    """)
