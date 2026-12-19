from alembic import op

revision = "007"
down_revision = "006"


def upgrade():
    op.execute("""
    create table expenses(
        period int not null, kind text check(kind in ('plan','actual')),
        reference text not null, amount numeric(18,2) not null check(amount>=0),
        currency text not null,rate numeric(16,6) not null check(rate>0),rated date,
        category text not null,vendor text not null,account text not null,vat_percent numeric(5,2) not null,
        rub_net numeric(22,2) not null check(rub_net>=0),
        primary key(period,kind,reference)
    );
    create table allocations(
        period int,kind text,reference text,system text references systems,share numeric(5,2) check(share>0 and share<=100),
        amount numeric(22,2) not null check(amount>=0),
        primary key(period,kind,reference,system),
        foreign key(period,kind,reference) references expenses
    );
    """)
