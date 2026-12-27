"""Store immutable billing scope and exact per-contract invoice allocations."""

from alembic import op

revision = "036"
down_revision = "035"


def upgrade():
    op.execute("""
        alter table expenses
            add column billing_start date,
            add column billing_end date,
            add column primary_document text,
            add column correction_of text,
            add column adjustment text,
            add constraint expense_billing_interval check (
                (billing_start is null and billing_end is null) or (
                    kind = 'actual' and category = 'license'
                    and billing_start is not null and billing_end is not null
                    and billing_start <= billing_end
                    and extract(year from billing_start) = period
                    and extract(year from billing_end) = period
                )
            ),
            add constraint expense_adjustment check (
                (correction_of is null and adjustment is null) or (
                    kind = 'actual' and category = 'license' and not included
                    and correction_of is not null and correction_of <> reference
                    and adjustment is not null and adjustment in ('debit', 'credit')
                    and primary_document is not null and amount > 0
                )
            ),
            add constraint expense_corrected_reference foreign key(period,kind,correction_of)
                references expenses(period,kind,reference);
        create unique index expenses_primary_document on expenses(period,lower(primary_document))
            where primary_document is not null;
        create table expense_contract_allocations (
            period integer not null,
            kind text not null check (kind = 'actual'),
            reference text not null,
            system text not null,
            contract text not null references licenses(contract),
            amount numeric(22,2) not null check (amount > 0),
            primary key(period,kind,reference,contract),
            foreign key(period,kind,reference,system) references allocations(period,kind,reference,system)
        );
        create index expense_contract_allocations_lookup
            on expense_contract_allocations(contract,period,reference);
        create trigger invalidate_finance after insert or update or delete or truncate
            on expense_contract_allocations for each statement execute function mark_finance_change();
    """)


def downgrade():
    op.execute("""
        do $$
        begin
            if exists(select 1 from expense_contract_allocations)
               or exists(select 1 from expenses where billing_start is not null or primary_document is not null
                         or correction_of is not null or adjustment is not null)
               or exists(select 1 from invoice_reconciliations where evidence ? 'through_month') then
                raise exception 'R12 financial records require restoration into a separate R11 database';
            end if;
        end $$;
        drop table expense_contract_allocations;
        drop index expenses_primary_document;
        alter table expenses
            drop constraint expense_corrected_reference,
            drop constraint expense_adjustment,
            drop constraint expense_billing_interval,
            drop column adjustment,
            drop column correction_of,
            drop column primary_document,
            drop column billing_end,
            drop column billing_start;
        update finance_clock set version=version+1;
    """)
