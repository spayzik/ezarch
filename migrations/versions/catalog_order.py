from alembic import op

revision = "024"
down_revision = "023"


def upgrade():
    op.execute("create collation catalog_numeric (provider=icu, locale='ru-u-kn-true')")


def downgrade():
    op.execute("drop collation catalog_numeric")
