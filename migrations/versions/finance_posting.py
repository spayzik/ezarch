"""Preserve accrual year and posting date separately on immutable ledger lines."""
from alembic import op

revision = "041"
down_revision = "040"


def upgrade():
    op.execute("""
        alter table expenses
        add column frequency text check (frequency in ('one_time','recurring','subscription')),
        add column attribution text check (attribution in ('direct','indirect')),
        add column posted_on date,
        add constraint expense_posting_date check (
            posted_on is null or (
              kind='actual' and primary_document is not null
              and extract(year from posted_on) between period and 2100
              and (extract(year from posted_on)=period or adjustment is not null)
            )
        );
        create unique index expenses_posting_document
        on expenses(coalesce(extract(year from posted_on)::int,period),lower(primary_document))
        where primary_document is not null;
    """)


def downgrade():
    op.execute("""
        do $$
        begin
            if exists(select from expenses where posted_on is not null or
              frequency is not null or attribution is not null) then
                raise exception 'R13 postings require restoration into a separate database';
            end if;
        end $$;
        drop index expenses_posting_document;
        alter table expenses drop constraint expense_posting_date,
          drop column posted_on, drop column frequency, drop column attribution;
    """)
