"""add privacy-minimal device heartbeat history"""

import sqlalchemy as sa
from alembic import op

revision = "5b741091f1c2"
down_revision = "79e17d03de31"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "device_heartbeats",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("background_ready", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "device_id"], ["devices.organization_id", "devices.id"]
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_device_heartbeats_device_id", "device_heartbeats", ["device_id"])
    op.create_index(
        "ix_device_heartbeats_organization_id", "device_heartbeats", ["organization_id"]
    )
    op.create_index(
        "ix_device_heartbeats_organization_created_at",
        "device_heartbeats",
        ["organization_id", "created_at"],
    )


def downgrade():
    op.drop_table("device_heartbeats")
