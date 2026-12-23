"""Preserve checked invoice sets and their cancellations."""

from alembic import op

revision = "034"
down_revision = "033"


def upgrade():
    op.execute("""
        create table invoice_reconciliations (
            id bigint generated always as identity primary key,
            contract text not null references licenses,
            period integer not null check(period between 2000 and 2100),
            fingerprint text not null,
            evidence jsonb not null,
            actor text not null,
            created timestamptz not null default now(),
            cancellation jsonb
        );
        create unique index invoice_reconciliation_active on
            invoice_reconciliations(contract,period) where cancellation is null;
        create trigger invalidate_finance after insert or update or delete or truncate
            on invoice_reconciliations for each statement execute function mark_finance_change();
    """)


def downgrade():
    op.execute("drop table invoice_reconciliations; update finance_clock set version=version+1")
