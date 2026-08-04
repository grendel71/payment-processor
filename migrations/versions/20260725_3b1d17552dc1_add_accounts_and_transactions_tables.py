"""add accounts and transactions tables

Revision ID: 3b1d17552dc1
Revises: 7bc15a4f6589
Create Date: 2026-07-25 16:07:06.164899

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "3b1d17552dc1"
down_revision: Union[str, None] = "7bc15a4f6589"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create accounts table
    op.create_table(
        "accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("type", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    # Create transactions table
    op.create_table(
        "transactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column(
            "source",
            sa.Enum("payments-api", "plaid", "manual", name="transaction_source"),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(255), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("description", sa.String(512), nullable=True),
        sa.Column(
            "status",
            sa.Enum("pending", "reconciled", "unmatched", name="transaction_status"),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("posted_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "account_id", "idempotency_key", name="uq_account_idempotency"
        ),
    )
    op.create_index(
        op.f("ix_transactions_account_id"), "transactions", ["account_id"], unique=False
    )

    # Extend audit_events table
    op.add_column(
        "audit_events", sa.Column("entity_type", sa.String(32), nullable=True)
    )
    op.add_column("audit_events", sa.Column("entity_id", sa.Uuid(), nullable=True))
    op.alter_column(
        "audit_events", "payment_id", existing_type=sa.Uuid(), nullable=True
    )

    # Seed default account
    op.execute(
        "INSERT INTO accounts (id, name, type) VALUES "
        "('550e8400-e29b-41d4-a716-446655440001', 'Main Operating Account', 'checking')"
    )


def downgrade() -> None:
    # Remove audit_events extensions
    op.alter_column(
        "audit_events", "payment_id", existing_type=sa.Uuid(), nullable=False
    )
    op.drop_column("audit_events", "entity_id")
    op.drop_column("audit_events", "entity_type")

    # Drop transactions table
    op.drop_index(op.f("ix_transactions_account_id"), table_name="transactions")
    op.drop_table("transactions")

    # Drop accounts table
    op.drop_table("accounts")
