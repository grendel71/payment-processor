"""add transaction_reconciled to audit_event_type enum

Revision ID: 16a45f0e8b91
Revises: 4887786d9add
Create Date: 2026-07-27 22:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '16a45f0e8b91'
down_revision: Union[str, None] = '4887786d9add'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE audit_event_type ADD VALUE IF NOT EXISTS 'transaction_reconciled'")


def downgrade() -> None:
    pass
