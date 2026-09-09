"""reconciliation cases and payment reversals"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c19a37f42e81"
down_revision = "a328b0887b6e"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("payments_order_id_key", "payments", type_="unique")
    op.drop_constraint("payments_status_check", "payments", type_="check")
    op.create_check_constraint(
        "payments_status_check", "payments", "status IN ('CONFIRMED','REVERSED')"
    )
    op.create_index(
        "uq_confirmed_payment_order",
        "payments",
        ["order_id"],
        unique=True,
        postgresql_where=sa.text("order_id IS NOT NULL AND status = 'CONFIRMED'"),
    )
    op.drop_constraint("payment_matches_order_id_key", "payment_matches", type_="unique")
    op.create_table(
        "reconciliation_cases",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=True),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("reason_codes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("conflicts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("candidate_order_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("resolved_by", sa.Uuid(), nullable=True),
        sa.Column("resolution_note", sa.String(length=500), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("decision IN ('AUTO_MATCH','MANUAL_REVIEW','NO_MATCH','REJECTED')"),
        sa.CheckConstraint("score BETWEEN 0 AND 100"),
        sa.CheckConstraint("status IN ('OPEN','RESOLVED')"),
        sa.ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "order_id"], ["orders.organization_id", "orders.id"]
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "payment_id"], ["payments.organization_id", "payments.id"]
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "transaction_id"],
            ["incoming_transactions.organization_id", "incoming_transactions.id"],
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["resolved_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("transaction_id"),
    )
    for column in [
        "application_id",
        "order_id",
        "organization_id",
        "payment_id",
        "status",
        "transaction_id",
    ]:
        op.create_index(f"ix_reconciliation_cases_{column}", "reconciliation_cases", [column])


def downgrade():
    for column in [
        "transaction_id",
        "status",
        "payment_id",
        "organization_id",
        "order_id",
        "application_id",
    ]:
        op.drop_index(
            f"ix_reconciliation_cases_{column}",
            table_name="reconciliation_cases",
            if_exists=True,
        )
    op.drop_table("reconciliation_cases")
    op.create_unique_constraint(
        "payment_matches_order_id_key", "payment_matches", ["order_id"]
    )
    op.drop_index("uq_confirmed_payment_order", table_name="payments")
    op.drop_constraint("payments_status_check", "payments", type_="check")
    op.create_check_constraint("payments_status_check", "payments", "status = 'CONFIRMED'")
    op.create_unique_constraint("payments_order_id_key", "payments", ["order_id"])
