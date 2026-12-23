"""Constrain neighborhood lookups by environment before touching flow rows."""

from alembic import op

revision = "035"
down_revision = "034"


def upgrade():
    op.execute("""
        create index flows_sender_environment_idx on flows(sender,(data->>'environment'));
        create index flows_receiver_environment_idx on flows(receiver,(data->>'environment'));
    """)


def downgrade():
    op.execute("""
        drop index flows_receiver_environment_idx;
        drop index flows_sender_environment_idx;
    """)
