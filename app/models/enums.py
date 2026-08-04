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
    CLOSE_RUN_TRANSITIONED = "close_run_transitioned"
    CLOSE_RUN_FINALIZE_FAILED = "close_run_finalize_failed"
    CLOSE_RUN_FINALIZED = "close_run_finalized"
    FORECAST_CREATED = "forecast_created"


class BudgetStatus(str, Enum):
    ACTIVE = "active"
    FINALIZED = "finalized"


class CloseRunStatus(str, Enum):
    OPEN = "open"
    RECONCILING = "reconciling"
    REVIEWING = "reviewing"
    FINALIZED = "finalized"
    FAILED = "failed"


class VarianceSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"
