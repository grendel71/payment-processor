"""add idempotency_key column to budgets table

Revision ID: 84d111b365b1
Revises: 63053ea0c6b4
Create Date: 2026-07-25 17:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '84d111b365b1'
down_revision: Union[str, None] = '63053ea0c6b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'budgets',
        sa.Column('idempotency_key', sa.String(64), nullable=False, server_default=''),
    )
    op.create_unique_constraint(
        'uq_budget_idempotency', 'budgets', ['idempotency_key']
    )
    # Remove server_default now that existing rows have been populated
    op.alter_column('budgets', 'idempotency_key', server_default=None)


def downgrade() -> None:
    op.drop_constraint('uq_budget_idempotency', 'budgets', type_='unique')
    op.drop_column('budgets', 'idempotency_key')
