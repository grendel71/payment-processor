"""add forecast_created to audit_event_type enum

Revision ID: cd54ce8ba588
Revises: 38750cb14584
Create Date: 2026-07-27 22:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'cd54ce8ba588'
down_revision: Union[str, None] = '38750cb14584'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE audit_event_type ADD VALUE IF NOT EXISTS 'forecast_created'")


def downgrade() -> None:
    pass
