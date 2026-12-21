"""Keep delivery receipts private and link owner answers to review."""

from alembic import op

revision = "027"
down_revision = "026"


def upgrade():
    op.execute("""
    create table comment_receipts (
      actor text not null, request_id text not null,
      message integer not null unique references events(id),
      primary key(actor,request_id)
    );
    insert into comment_receipts(actor,request_id,message)
      select actor,detail->>'request_id',id from events where action='comment'
      and actor is not null and detail->>'request_id' is not null order by id on conflict do nothing;
    update events set detail=detail-'request_id' where action='comment' and detail ? 'request_id';
    create table owner_requests(
      id bigserial primary key,
      system_code text not null, recipient text not null, team text not null,
      requested_by text not null, created timestamptz not null default now(),
      answered timestamptz, proposal integer unique references proposals,
      cancelled timestamptz,
      check((answered is null)=(proposal is null)),
      check(answered is null or cancelled is null)
    );
    create unique index owner_request_open on owner_requests(system_code,recipient)
      where answered is null and cancelled is null;
    create index owner_inbox on owner_requests(recipient,id desc);
    """)


def downgrade():
    op.execute("drop table owner_requests,comment_receipts")
