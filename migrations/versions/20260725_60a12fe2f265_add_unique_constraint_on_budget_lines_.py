"""add unique constraint on budget_lines (budget_id, category)

Revision ID: 60a12fe2f265
Revises: 9c012e4f5678
Create Date: 2026-07-25 18:24:24.678212

"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "60a12fe2f265"
down_revision: Union[str, None] = "9c012e4f5678"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_budget_lines_budget_category",
        "budget_lines",
        ["budget_id", "category"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_budget_lines_budget_category",
        "budget_lines",
        type_="unique",
    )
