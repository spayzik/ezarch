"""Signed registry operations and immutable snapshots of withdrawn records."""

from alembic import op

revision = "038"
down_revision = "037"


def upgrade():
    op.execute("""
        alter table changes add column registry_action jsonb,
                            add column registry_archive jsonb;
        create unique index one_registry_reversal
            on changes ((registry_action->>'target'))
            where status='published' and registry_action ? 'target';
    """)


def downgrade():
    op.execute("""
        do $$
        begin
            if exists(select from changes where registry_action is not null) then
                raise exception 'Restore a pre-038 snapshot to preserve registry history';
            end if;
        end $$;
        drop index one_registry_reversal;
        alter table changes drop column registry_action, drop column registry_archive;
    """)
