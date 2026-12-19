from alembic import op

revision = "014"
down_revision = "013"


def upgrade():
    op.execute("""
    create table saving_proofs(
      contract text references licenses,period int not null,kind text not null default 'actual' check(kind='actual'),
      reference text not null,system text not null,document text not null check(length(trim(document))>0),
      baseline numeric(22,2) not null,paid numeric(22,2) not null,transition numeric(22,2) not null check(transition>=0),
      net numeric(22,2) generated always as (baseline-paid-transition) stored,
      actor text not null,created timestamptz not null default now(),primary key(contract,period),
      unique(period,reference),unique(period,document),
      foreign key(period,kind,reference,system) references allocations
    );
    """)
