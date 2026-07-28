"""add_close_run_finalized_audit_event

Revision ID: 84cf262d5f13
Revises: 9e8282f4faa0
Create Date: 2026-07-27 20:35:34.526738

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '84cf262d5f13'
down_revision: Union[str, None] = '9e8282f4faa0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE audit_event_type ADD VALUE IF NOT EXISTS 'close_run_finalized'")


def downgrade() -> None:
    pass
