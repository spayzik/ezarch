from alembic import op

revision = "009"
down_revision = "008"


def upgrade():
    op.execute("""
    create table audit_scope(id integer primary key check(id=1), version int not null default 1,
        domains text[] not null default '{}', hidden text[] not null default '{}');
    insert into audit_scope(id) values(1);
    create view scoped_systems as
        select s.* from systems s join audit_scope a on s.data->>'domain'=any(a.domains);
    create view scoped_flows as
        select f.* from flows f join scoped_systems a on f.sender=a.id join scoped_systems b on f.receiver=b.id;
    create view scoped_fields as
        select f.* from fields f join scoped_flows t on f.flow=t.id
        join scoped_systems s on f.master=s.id join audit_scope a on not(f.id=any(a.hidden));
    create view scoped_mapping as
        select m.* from mapping m join scoped_fields a on m.src=a.id join scoped_fields b on m.dst=b.id;
    create view scoped_contracts as
        select v.flow,v.revision,v.version,v.current_version,
          (select jsonb_agg(f.data order by f.id) from scoped_fields f where f.flow=v.flow) as fields,
          coalesce((select jsonb_agg(to_jsonb(l) order by l.rule->>'external_id')
            from field_links l join scoped_mapping m on m.id=l.rule->>'external_id'
            where origin=v.flow or destination=v.flow),'[]'::jsonb) as mappings
        from contract_versions v join scoped_flows f on v.flow=f.id
        where current_version and exists(select from scoped_fields where flow=v.flow);
    """)
