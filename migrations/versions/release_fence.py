"""Private, expiring exports and an isolation gate for restored copies."""
from alembic import op

revision = "042"
down_revision = "041"


def upgrade():
    op.execute("""
        create table pending_downloads (
            id uuid primary key default gen_random_uuid(), sid text not null unique,
            principal uuid not null, role text not null, version bigint not null,
            valid_until timestamptz not null default now()+interval '10 minutes',
            mime text not null, filename text not null, content bytea not null
        );
        create index expired_downloads on pending_downloads(valid_until);
        alter table jobs add column issued_sid text;
        create index outstanding_session_jobs on jobs(issued_sid) where issued_sid is not null;
        create function close_ticket() returns trigger language plpgsql as $$
        begin
            delete from pending_downloads where sid=old.sid;
            update jobs set payload='{}',result='{"error":"Сеанс завершён"}',
                status='cancelled',issued_sid=null,lease=null,finished=now()
                where issued_sid=old.sid and kind='assistant';
            return old;
        end $$;
        create trigger close_ticket after delete on web_sessions
            for each row execute function close_ticket();
        create table restore_hold (singleton boolean primary key default true check(singleton),
            since timestamptz not null default clock_timestamp());
        create function quarantine_restore() returns void language plpgsql as $$
        begin
            insert into restore_hold default values on conflict do nothing;
            delete from web_sessions;
            delete from pending_downloads;
        end $$;
    """)


def downgrade():
    op.execute("""
        do $$ begin
            if exists(select from restore_hold) then
                raise exception 'Reconcile the isolated copy first';
            end if;
        end $$;
        drop function quarantine_restore();
        drop table restore_hold;
        drop trigger close_ticket on web_sessions;
        drop function close_ticket();
        alter table jobs drop column issued_sid;
        drop table pending_downloads;
    """)
