from alembic import op

revision = "008"
down_revision = "007"


def upgrade():
    op.execute("""
    alter table instances add column metric_label text, add column dashboard text;
    update instances set metric_label=id;
    alter table instances alter column metric_label set not null;
    create unique index unique_instance_target on instances(environment,metric_label);
    create table incident_paths(
      instance text, environment text, flow text references flows, evidence text not null,
      primary key(instance,environment,flow),foreign key(instance,environment) references instances);
    """)
