"""Optional local login, independent from OIDC subjects and grants."""

from alembic import op

revision = "040"
down_revision = "039"


def upgrade():
    op.execute("""
        alter table principals add column local_hash text,
        add constraint local_login_only check (local_hash is null or
            (issuer='urn:ezarch:local' and local_hash like '$argon2id$%'));
        create table local_login_limits (
            bucket text primary key,
            until_at timestamptz not null,
            attempts integer not null check(attempts > 0)
        );
        create index on local_login_limits(until_at);
    """)


def downgrade():
    op.execute("""
        do $$ begin
            if exists (select 1 from principals where local_hash is not null) then
                raise exception 'A local account exists. Restore from the pre-upgrade snapshot.';
            end if;
        end $$;
        drop table local_login_limits;
        alter table principals drop constraint local_login_only, drop column local_hash;
    """)
