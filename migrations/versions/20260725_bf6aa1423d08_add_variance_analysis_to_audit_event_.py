"""add variance_analysis to audit_event_type enum

Revision ID: bf6aa1423d08
Revises: 60a12fe2f265
Create Date: 2026-07-25 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'bf6aa1423d08'
down_revision: Union[str, None] = '60a12fe2f265'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE audit_event_type ADD VALUE IF NOT EXISTS 'variance_analysis'")


def downgrade() -> None:
    pass
