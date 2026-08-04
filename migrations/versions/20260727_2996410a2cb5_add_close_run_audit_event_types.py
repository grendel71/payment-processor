"""add close_run audit event types

Revision ID: 2996410a2cb5
Revises: 16a45f0e8b91
Create Date: 2026-07-27 20:29:28.571854

"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "2996410a2cb5"
down_revision: Union[str, None] = "16a45f0e8b91"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(
            "ALTER TYPE audit_event_type ADD VALUE IF NOT EXISTS 'close_run_transitioned'"
        )
        op.execute(
            "ALTER TYPE audit_event_type ADD VALUE IF NOT EXISTS 'close_run_finalize_failed'"
        )


def downgrade() -> None:
    pass
