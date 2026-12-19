from alembic import op

revision = "013"
down_revision = "012"


def upgrade():
    op.execute("""
    create table schedules(
      kind text check(kind in ('source','system')), target text, owner_group text not null,
      days int not null check(days between 1 and 3650), enabled boolean not null default true,
      primary key(kind,target)
    );
    create table attestations(
      system_id text references systems, revision int references changes(rev), verified_at timestamptz not null default now(),
      primary key(system_id,revision)
    );
    create table review_tasks(
      id serial primary key,kind text, target text, owner_group text not null, opened timestamptz default now(),
      closed timestamptz, reason text, change_id int references changes,
      foreign key(kind,target) references schedules
    );
    create unique index one_open_review on review_tasks(kind,target) where closed is null;
    create view due_reviews as
      select x.*, last_seen + make_interval(days=>days) as due,
       enabled and (last_seen is null or last_seen + make_interval(days=>days)<=now()) as overdue
      from (
        select s.*,case when s.kind='source' then o.observed else a.verified end last_seen
        from schedules s left join sources o on s.kind='source' and o.name=s.target
        left join (select system_id,max(verified_at) verified from attestations group by system_id) a
        on s.kind='system' and s.target=a.system_id
      ) x;
    """)
