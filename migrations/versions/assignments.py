from alembic import op

revision = "017"
down_revision = "016"


def upgrade():
    op.execute("""
    create table people(
      id uuid primary key default gen_random_uuid(),display_name text not null, team text not null,
      principal uuid unique references principals, demo_code text unique, check(principal is not null or demo_code is not null)
    );
    create table assignments(
      id bigserial primary key, interaction text not null, duty text check(duty in ('lead','deputy')),
      person uuid not null references people, assigned_by text not null,valid_from timestamptz not null default now(),valid_until timestamptz
    );
    create unique index assignment_current on assignments(interaction,duty) where valid_until is null;
    create view active_people as select p.id,p.display_name,p.team from people p left join principals u on p.principal=u.id
      where u.enabled or p.demo_code is not null;
    """)
