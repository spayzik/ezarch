from alembic import op

revision = "020"
down_revision = "019"


def upgrade():
    op.execute("""
    create table source_bindings(
      namespace text not null,kind text not null,external_id text not null,
      checksum text not null,revision int not null references changes(rev),
      primary key(namespace,kind,external_id),unique(kind,external_id)
    );
    create table import_evidence(
      change_id int references changes,namespace text not null,
      kind text not null,external_id text not null,
      file_name text not null,line int not null,checksum text not null,
      previous jsonb,job int references jobs,
      primary key(change_id,kind,external_id)
    );
    create index evidence_entity on import_evidence(kind,external_id);
    create table import_profiles(
      actor text,name text,settings jsonb not null,updated timestamptz not null default now(),primary key(actor,name)
    );
    """)
