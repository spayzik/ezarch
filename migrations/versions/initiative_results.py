"""Preserve non-license initiative evidence inside the financial perimeter."""

from alembic import op

revision = "033"
down_revision = "032"


def upgrade():
    op.execute("""
      alter table initiatives add column realization jsonb;
      create unique index initiative_payment on initiatives(period, lower(realization->>'reference')) where realization is not null;
      create unique index initiative_document on initiatives(period, lower(realization->>'document')) where realization is not null;
    """)


def downgrade():
    op.execute("""
      alter table initiatives drop column realization;
      update finance_clock set version=version+1;
    """)
