"""add reconciled immutability trigger to transactions

Revision ID: 1e5e0d527bd2
Revises: 4b0e8591edc5
Create Date: 2026-08-04 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "1e5e0d527bd2"
down_revision: Union[str, None] = "4b0e8591edc5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION pp_reject_reconciled_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF OLD.status = 'reconciled' THEN
                RAISE EXCEPTION 'transactions row with status=reconciled is immutable; UPDATE/DELETE forbidden';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            ELSE
                RETURN NEW;
            END IF;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER tr_transactions_reconciled_immutable
            BEFORE UPDATE OR DELETE ON transactions
            FOR EACH ROW EXECUTE FUNCTION pp_reject_reconciled_mutation();
    """)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS tr_transactions_reconciled_immutable ON transactions;"
    )
    op.execute("DROP FUNCTION IF EXISTS pp_reject_reconciled_mutation();")
