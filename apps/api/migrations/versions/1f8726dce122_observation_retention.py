"""allow encrypted observation payload erasure"""

import sqlalchemy as sa
from alembic import op

revision = "1f8726dce122"
down_revision = "5b741091f1c2"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("transaction_observations", "normalized_encrypted", nullable=True)


def downgrade():
    redacted = op.get_bind().scalar(
        sa.select(sa.func.count())
        .select_from(
            sa.table(
                "transaction_observations",
                sa.column("normalized_encrypted", sa.String()),
            )
        )
        .where(sa.column("normalized_encrypted").is_(None))
    )
    if redacted:
        raise RuntimeError("Cannot restore erased observation payloads during downgrade")
    op.alter_column(
        "transaction_observations",
        "normalized_encrypted",
        existing_type=sa.String(),
        nullable=False,
    )
