from alembic import op

revision = "011"
down_revision = "010"


def upgrade():
    op.execute("""
    alter table principals add column directory_name text, add column object_guid uuid,
      add constraint verified_directory foreign key(directory_name,object_guid) references directory(directory,guid) match full,
      add unique(directory_name,object_guid);
    create function block_directory_identity() returns trigger language plpgsql as $$
    begin
        if new.enabled is not true then
            update principals set enabled=false where directory_name=new.directory and object_guid=new.guid and enabled;
        end if;
        return new;
    end $$;
    create trigger block_account after update of enabled on directory
      for each row execute function block_directory_identity();
    create function check_grant() returns trigger language plpgsql as $$
    begin
        if new.enabled and new.directory_name is not null then
            perform 1 from directory where directory=new.directory_name and guid=new.object_guid and enabled for share;
            if not found then raise exception 'directory account unavailable' using errcode='23514'; end if;
        end if;
        return new;
    end $$;
    create trigger validate_grant before insert or update on principals for each row execute function check_grant();
    """)
