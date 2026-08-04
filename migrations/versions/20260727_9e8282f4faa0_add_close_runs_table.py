"""add close_runs table

Revision ID: 9e8282f4faa0
Revises: 2996410a2cb5
Create Date: 2026-07-27 20:29:41.806293

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "9e8282f4faa0"
down_revision: Union[str, None] = "2996410a2cb5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create close_runs table (enum will be auto-created by SQLAlchemy)
    op.create_table(
        "close_runs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "reconciling",
                "reviewing",
                "finalized",
                "failed",
                name="close_run_status",
                create_type=True,
            ),
            nullable=False,
        ),
        sa.Column("unmatched_count", sa.Integer(), nullable=False),
        sa.Column("report_json", postgresql.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("period", name="uq_close_runs_period"),
    )


def downgrade() -> None:
    op.drop_table("close_runs")
    op.execute("DROP TYPE close_run_status")
