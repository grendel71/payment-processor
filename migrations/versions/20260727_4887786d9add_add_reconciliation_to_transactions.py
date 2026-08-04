"""add reconciliation to transactions

Revision ID: 4887786d9add
Revises: ce951c7587e2
Create Date: 2026-07-27 20:16:59.692980

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "4887786d9add"
down_revision: Union[str, None] = "ce951c7587e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add payment_id FK column (nullable — transactions may not yet be reconciled)
    op.add_column(
        "transactions",
        sa.Column("payment_id", sa.Uuid(), nullable=True),
    )
    # Add matched_at timestamp (nullable — populated during reconciliation)
    op.add_column(
        "transactions",
        sa.Column("matched_at", sa.DateTime(), nullable=True),
    )
    # Create index on payment_id for efficient lookups during reconciliation
    op.create_index(
        op.f("ix_transactions_payment_id"),
        "transactions",
        ["payment_id"],
        unique=False,
    )
    # Create FK with explicit name so downgrade can cleanly drop it
    op.create_foreign_key(
        "fk_transactions_payment_id",
        "transactions",
        "payments",
        ["payment_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_transactions_payment_id",
        "transactions",
        type_="foreignkey",
    )
    op.drop_index(
        op.f("ix_transactions_payment_id"),
        table_name="transactions",
    )
    op.drop_column("transactions", "matched_at")
    op.drop_column("transactions", "payment_id")
