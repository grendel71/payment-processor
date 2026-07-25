"""add credit to ledger_entry_type enum

Revision ID: 7bc15a4f6589
Revises: 2a9bc569b23c
Create Date: 2026-07-25 15:37:02.812976

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7bc15a4f6589'
down_revision: Union[str, None] = '2a9bc569b23c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE ledger_entry_type ADD VALUE IF NOT EXISTS 'credit'")


def downgrade() -> None:
    pass
