"""Recognize the isolated Enterprise demo dataset."""

from alembic import op

revision = "037"
down_revision = "036"


def upgrade():
    op.execute("""
        alter table org drop constraint org_dataset_check;
        alter table org add constraint org_dataset_check
            check(dataset in ('north','publication','enterprise'));
    """)


def downgrade():
    op.execute("""
        do $$
        begin
            if exists(select 1 from org where dataset='enterprise') then
                raise exception 'Restore the 036 snapshot before switching an Enterprise demo database';
            end if;
        end $$;
        alter table org drop constraint org_dataset_check;
        alter table org add constraint org_dataset_check
            check(dataset in ('north','publication'));
    """)
