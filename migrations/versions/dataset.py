from alembic import op

revision = "018"
down_revision = "017"


def upgrade():
    op.execute(
        "alter table org add column dataset text check(dataset in ('north','publication'))"
    )
