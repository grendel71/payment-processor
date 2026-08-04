"""add budgets and variance alerts tables

Revision ID: 63053ea0c6b4
Revises: 3b1d17552dc1
Create Date: 2026-07-25 16:39:17.187761

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "63053ea0c6b4"
down_revision: Union[str, None] = "3b1d17552dc1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create budgets table
    op.create_table(
        "budgets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("active", "finalized", name="budget_status"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    # Create budget_lines table with FK to budgets + positive-amount check
    op.create_table(
        "budget_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("budget_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.CheckConstraint("amount_cents > 0", name="ck_budget_lines_amount_positive"),
        sa.ForeignKeyConstraint(["budget_id"], ["budgets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_budget_lines_budget_id"), "budget_lines", ["budget_id"], unique=False
    )

    # Create variance_alerts table (RESTRICT: audit-trail evidence, must not be destroyed silently)
    op.create_table(
        "variance_alerts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("budget_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column(
            "severity",
            sa.Enum("info", "warning", "critical", name="variance_severity"),
            nullable=False,
        ),
        sa.Column("actual_cents", sa.Integer(), nullable=False),
        sa.Column("budget_cents", sa.Integer(), nullable=False),
        sa.Column("pct_variance", sa.Numeric(6, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["budget_id"], ["budgets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_variance_alerts_budget_id"),
        "variance_alerts",
        ["budget_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_variance_alerts_budget_id"), table_name="variance_alerts")
    op.drop_table("variance_alerts")
    op.drop_index(op.f("ix_budget_lines_budget_id"), table_name="budget_lines")
    op.drop_table("budget_lines")
    op.drop_table("budgets")
    # Drop native PG enum types after tables that reference them are gone.
    op.execute("DROP TYPE IF EXISTS variance_severity CASCADE")
    op.execute("DROP TYPE IF EXISTS budget_status CASCADE")
