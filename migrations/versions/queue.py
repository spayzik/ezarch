from alembic import op

revision = "006"
down_revision = "005"


def upgrade():
    op.execute("""
    alter table jobs add column kind text not null default 'import' check(kind in ('import','assistant','legacy')),
       add column created timestamptz not null default now(),add column available timestamptz not null default now(),
       add column heartbeat timestamptz, add column finished timestamptz,add column request_key text,add column fingerprint text;
    update jobs set kind=case when payload ? 'assistant' or result ? 'facts' then 'assistant'
                              when payload ? 'files' or result ? 'items' then 'import' else 'legacy' end;
    create unique index jobs_key on jobs(actor,kind,request_key);
    create index jobs_pending on jobs(available,id) where status in ('queued','running','retry');
    create index jobs_history on jobs(actor,kind,id desc);
    create table job_log(id bigserial primary key, job int references jobs not null, status text not null,
        attempt int not null, created timestamptz not null default now());
    create index on job_log(job,id);
    create function record_job() returns trigger language plpgsql as $$
    begin
        insert into job_log(job,status,attempt) values(new.id,new.status,new.attempt);
        return new;
    end $$;
    create trigger job_transitions after insert or update of status on jobs for each row execute function record_job();
    """)
