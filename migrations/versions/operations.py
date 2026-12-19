from alembic import op

revision = "019"
down_revision = "018"


def upgrade():
    op.execute("""
    create table operational_links (
        id bigserial primary key,
        provider text not null, consumer text not null, environment text not null,
        service text not null,process text not null,flow text references flows,
        fallback text not null,evidence text not null,actor text not null,revision int not null,
        starts timestamptz not null default now(),ends timestamptz,
        foreign key(provider,environment) references instances,
        foreign key(consumer,environment) references instances,
        check(provider<>consumer),check(ends is null or starts<=ends)
    );
    create unique index current_service on operational_links(provider,consumer,environment,service,process) where ends is null;
    create index service_provider on operational_links(environment,provider);
    create table placements (
        id bigserial primary key,instance text not null,environment text not null,
        resource text not null,kind text not null,evidence text not null,
        actor text not null,revision int not null,starts timestamptz not null default now(),ends timestamptz,
        foreign key(instance,environment) references instances,check(ends is null or starts<=ends)
    );
    create unique index current_placement on placements(instance,environment,resource,kind) where ends is null;
    create table incident_effects (
        incident_id integer references incident,service_id bigint references operational_links,
        proof text not null,actor text not null,created timestamptz not null default now(),
        primary key(incident_id,service_id)
    );
    """)
