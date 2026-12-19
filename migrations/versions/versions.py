from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute("""
    create table contract_versions(
        flow text not null references flows,
        revision integer not null references changes(rev),
        version text not null,
        fields jsonb not null,
        mappings jsonb not null,
        current_version boolean not null default true,
        primary key(flow,revision)
    );
    create unique index one_current_contract on contract_versions(flow) where current_version;
    create table outbox(
        revision integer primary key references changes(rev),
        created timestamptz not null default now(),
        delivered timestamptz
    );
    alter table changes add column removed_fields text[] not null default '{}';
    alter table changes add column signed_digest text;
    alter table changes add column published_at timestamptz;
    insert into events(actor,action,detail) select 'migration-005','review_reset',jsonb_build_object('id',id,'votes',votes,'status',status) from changes where status in ('approved','in_review');
    update changes set status='draft',votes='{}' where status in ('approved','in_review');
    create index on mapping(src);
    create index on mapping(dst);
    create unique index unique_field_path on fields(flow,(data->>'path'));
    create view field_links as
        select a.flow as origin,b.flow as destination,a.data as source,m.data as rule,b.data as target
        from mapping m join fields a on a.id=m.src join fields b on b.id=m.dst;
    create function capture_contracts(targets text[],stamp int) returns void language plpgsql as $$
    begin
        update contract_versions set current_version=false where current_version and flow=any(targets);
        insert into contract_versions(flow,revision,version,fields,mappings)
        select f.flow,stamp,max(f.data->>'contract_version'),jsonb_agg(f.data order by f.id),
            coalesce((select jsonb_agg(to_jsonb(l) order by l.rule->>'external_id') from field_links l
                      where l.origin=f.flow or l.destination=f.flow),'[]'::jsonb)
        from fields f where f.flow=any(targets) group by f.flow;
    end $$;
    select capture_contracts(array(select distinct flow from fields),rev) from org where rev>0;
    """)
