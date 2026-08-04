"""Ensure SQLAlchemy resolves forward-reference relationships in the correct order."""

from app.models.enums import (  # noqa: F401
    AuditEventType as AuditEventType,
    BudgetStatus as BudgetStatus,
    LedgerEntryType as LedgerEntryType,
    PaymentStatus as PaymentStatus,
    TransactionSource as TransactionSource,
    TransactionStatus as TransactionStatus,
    VarianceSeverity as VarianceSeverity,
)
from app.models.account import Account  # noqa: F401
from app.models.payment import Payment  # noqa: F401
from app.models.ledger_entry import LedgerEntry  # noqa: F401
from app.models.audit_event import AuditEvent  # noqa: F401
from app.models.settlement import Settlement, SettlementPayment  # noqa: F401
from app.models.transaction import Transaction  # noqa: F401
from app.models.variance_alert import VarianceAlert  # noqa: F401  # must precede Budget (Budget → VarianceAlert relationship)
from app.models.budget import Budget, BudgetLine  # noqa: F401
from app.models.forecast import Forecast  # noqa: F401
