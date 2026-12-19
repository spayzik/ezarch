from alembic import op

revision = "022"
down_revision = "021"


def upgrade():
    op.execute("""
    create table peer_reviews(
      proposal int primary key references proposals,requester text not null,requested timestamptz not null default now(),
      recipient text not null,responder text,decision text check(decision in ('confirm','reject')),
      note text,answered timestamptz,
      check(requester<>recipient), check(responder is null or responder=recipient)
    );
    """)
