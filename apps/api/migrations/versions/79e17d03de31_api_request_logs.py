"""add privacy-safe API request logs"""

import sqlalchemy as sa
from alembic import op

revision = "79e17d03de31"
down_revision = "6c0fe490ba31"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "api_request_logs",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("api_key_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("path", sa.String(length=512), nullable=False),
        sa.Column("ip_address", sa.String(length=64)),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["api_key_id"], ["api_keys.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_api_request_logs_api_key_id", "api_request_logs", ["api_key_id"])
    op.create_index("ix_api_request_logs_application_id", "api_request_logs", ["application_id"])
    op.create_index("ix_api_request_logs_organization_id", "api_request_logs", ["organization_id"])
    op.create_index("ix_api_request_logs_request_id", "api_request_logs", ["request_id"])


def downgrade():
    op.drop_table("api_request_logs")
