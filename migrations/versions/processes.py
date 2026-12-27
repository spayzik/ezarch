"""Versioned business processes and explicit incident evidence."""

from alembic import op

revision = "039"
down_revision = "038"


def upgrade():
    op.execute("""
        create table business_processes(
            id bigint generated always as identity primary key,
            revision int not null default 1 check(revision>0),
            data jsonb not null
        );
        create unique index process_name_domain on business_processes
            (lower(data->>'domain'),lower(data->>'name'));
        create table process_revisions(
            id bigint references business_processes,
            revision int not null,
            data jsonb not null,
            actor text not null,
            architecture_revision int not null,
            created timestamptz not null default clock_timestamp(),
            primary key(id,revision)
        );
        create table process_disruptions(
            id bigint not null,
            revision int not null,
            incident_id int references incident,
            proof text not null,
            actor text not null,
            created timestamptz not null default clock_timestamp(),
            primary key(id,incident_id),
            foreign key(id,revision) references process_revisions
        );
    """)


def downgrade():
    op.execute("""
        do $$ begin
            if exists(select from business_processes) then
                raise exception 'Process history must be preserved. Restore a verified snapshot.';
            end if;
        end $$;
        drop table process_disruptions,process_revisions,business_processes;
    """)
