"""Track the contract, rate source and treatment of annual baseline detail."""

from alembic import op

revision = "026"
down_revision = "025"


def upgrade():
    op.execute("""
    alter table expenses
        add column rate_source text,
        add column contract text references licenses(contract),
        add column included boolean not null default false;
    """)


def downgrade():
    op.execute("""
    alter table expenses drop column included, drop column contract, drop column rate_source;
    """)
