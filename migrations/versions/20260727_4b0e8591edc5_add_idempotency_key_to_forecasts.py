"""add idempotency_key column to forecasts table

Revision ID: 4b0e8591edc5
Revises: cd54ce8ba588
Create Date: 2026-07-27 22:01:00.000000

Mirrors the pattern from 20260725_84d111b365b1 (add idempotency_key to budgets):
  1. Add column with server_default='' (NOT NULL, UNIQUE)
  2. Remove server_default now that existing rows are backfilled
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "4b0e8591edc5"
down_revision: Union[str, None] = "cd54ce8ba588"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "forecasts",
        sa.Column("idempotency_key", sa.String(64), nullable=False, server_default=""),
    )
    op.create_unique_constraint(
        "uq_forecast_idempotency", "forecasts", ["idempotency_key"]
    )
    # Remove server_default now that existing rows have been populated
    op.alter_column("forecasts", "idempotency_key", server_default=None)


def downgrade() -> None:
    op.drop_constraint("uq_forecast_idempotency", "forecasts", type_="unique")
    op.drop_column("forecasts", "idempotency_key")
