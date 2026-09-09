"""add outbox leases and device offline notification state"""

import sqlalchemy as sa
from alembic import op

revision = "f4b2c6901d73"
down_revision = "dc41f7c52a90"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("devices", sa.Column("offline_notified_at", sa.DateTime(timezone=True)))
    op.add_column("outbox_events", sa.Column("locked_at", sa.DateTime(timezone=True)))
    op.add_column("outbox_events", sa.Column("lock_token", sa.Uuid()))
    op.create_index("ix_outbox_events_locked_at", "outbox_events", ["locked_at"])
    op.create_check_constraint(
        "outbox_events_status_check",
        "outbox_events",
        "status IN ('PENDING','PROCESSING','PROCESSED','DEAD')",
    )


def downgrade():
    op.drop_constraint("outbox_events_status_check", "outbox_events", type_="check")
    op.drop_index("ix_outbox_events_locked_at", table_name="outbox_events")
    op.drop_column("outbox_events", "lock_token")
    op.drop_column("outbox_events", "locked_at")
    op.drop_column("devices", "offline_notified_at")
