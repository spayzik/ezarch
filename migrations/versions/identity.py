from alembic import op

revision = "010"
down_revision = "009"


def upgrade():
    op.execute("""
    create table principals(
        id uuid primary key default gen_random_uuid(), issuer text not null, subject text not null,
        role text not null, enabled boolean not null default true,
        unique(issuer,subject)
    );
    create table web_sessions(
        sid text primary key, principal uuid not null references principals, csrf text not null,
        expires timestamptz not null
    );
    create index on web_sessions(principal);
    create table signatures(
        change_id int references changes, role text not null, signer text not null, digest text not null,
        primary key(change_id,role),unique(change_id,signer)
    );
    insert into signatures select id,v,v,signed_digest from changes,unnest(votes) v
       where signed_digest is not null;
    create function expire_principal() returns trigger language plpgsql as $$
    begin
        delete from web_sessions where principal=new.id;
        update jobs set payload='{}',result='{"error":"Доступ изменился"}',status='cancelled',finished=now()
          where actor=new.id::text;
        return new;
    end $$;
    create trigger revoke_sessions after update of enabled,role,issuer,subject on principals
    for each row execute function expire_principal();
    """)
