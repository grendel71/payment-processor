"""add created_at to budget_lines for deterministic ordering

Revision ID: ce951c7587e2
Revises: bf6aa1423d08
Create Date: 2026-07-25 18:58:51.280548

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "ce951c7587e2"
down_revision: Union[str, None] = "bf6aa1423d08"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "budget_lines",
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    # Remove server_default so the Python-side default (_utcnow) takes
    # over for future inserts, matching every other created_at in the schema.
    op.alter_column("budget_lines", "created_at", server_default=None)


def downgrade() -> None:
    op.drop_column("budget_lines", "created_at")
