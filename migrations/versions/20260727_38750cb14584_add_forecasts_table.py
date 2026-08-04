"""add forecasts table

Revision ID: 38750cb14584
Revises: 84cf262d5f13
Create Date: 2026-07-27 21:13:28.963052

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "38750cb14584"
down_revision: Union[str, None] = "84cf262d5f13"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "forecasts",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("projected_balance_cents", sa.Integer(), nullable=False),
        sa.Column("assumptions", postgresql.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("forecasts")
