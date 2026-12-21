"""Finance scopes, initiative decisions and explicit legacy condition reviews."""

from alembic import op

revision = "029"
down_revision = "028"


def upgrade():
    op.execute("""
    create table finance_scopes(
      actor text primary key, domains text[] not null,
      updated timestamptz not null default now(), changed_by text not null
    );
    create table initiatives(
      id bigserial primary key, period integer not null check(period between 2000 and 2100),
      system text not null references systems, source text not null, owner text not null,
      due date not null, evidence text not null, amount numeric(22,2) not null check(amount>0),
      contract text references licenses(contract), reference text, kind text check(kind in ('plan','actual')),
      check(contract is not null or reference is not null),
      check((reference is null)=(kind is null)),
      foreign key(period,kind,reference,system) references allocations(period,kind,reference,system),
      status text not null default 'candidate' check(status in ('candidate','approved','rejected','realized')),
      actor text not null, created timestamptz not null default now(), updated timestamptz not null default now(),
      fingerprint text not null unique, decision text, decided_by text
    );
    create index initiatives_by_period on initiatives(period,system);
    create table license_reviews(
      id bigserial primary key, contract text not null references licenses(contract), actor text not null,
      before jsonb not null, after jsonb not null, source text not null,
      created timestamptz not null default now()
    );
    update finance_clock set version=version+1;
    """)
    for table in ("finance_scopes", "initiatives", "license_reviews"):
        op.execute(f"""create trigger invalidate_finance after insert or update or delete or truncate
            on {table} for each statement execute function mark_finance_change()""")


def downgrade():
    op.execute("""
       drop table license_reviews,initiatives,finance_scopes;
       update finance_clock set version=version+1;
    """)
