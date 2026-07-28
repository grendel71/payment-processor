"""Domain enums for the payments domain model."""
from enum import Enum


class TransactionSource(str, Enum):
    PAYMENTS_API = "payments-api"
    PLAID = "plaid"
    MANUAL = "manual"


class TransactionStatus(str, Enum):
    PENDING = "pending"
    RECONCILED = "reconciled"
    UNMATCHED = "unmatched"


class PaymentStatus(str, Enum):
    PENDING = "pending"
    SETTLED = "settled"
    FAILED = "failed"


class LedgerEntryType(str, Enum):
    DEBIT = "debit"
    CREDIT = "credit"


class AuditEventType(str, Enum):
    PAYMENT_CREATED = "payment_created"
    SETTLEMENT_INITIATED = "settlement_initiated"
    SETTLEMENT_SUCCEEDED = "settlement_succeeded"
    SETTLEMENT_FAILED = "settlement_failed"
    TRANSACTION_CREATED = "transaction_created"
    BUDGET_CREATED = "budget_created"
    VARIANCE_ANALYSIS = "variance_analysis"
    TRANSACTION_RECONCILED = "transaction_reconciled"


class BudgetStatus(str, Enum):
    ACTIVE = "active"
    FINALIZED = "finalized"


class VarianceSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"
