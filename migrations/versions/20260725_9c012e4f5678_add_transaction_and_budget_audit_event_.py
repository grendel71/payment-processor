"""add transaction_created and budget_created to audit_event_type enum

Revision ID: 9c012e4f5678
Revises: 84d111b365b1
Create Date: 2026-07-25 18:00:00.000000

"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "9c012e4f5678"
down_revision: Union[str, None] = "84d111b365b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(
            "ALTER TYPE audit_event_type ADD VALUE IF NOT EXISTS 'transaction_created'"
        )
        op.execute(
            "ALTER TYPE audit_event_type ADD VALUE IF NOT EXISTS 'budget_created'"
        )


def downgrade() -> None:
    pass
