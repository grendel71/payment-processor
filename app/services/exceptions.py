"""Domain exceptions raised by the payment service.

Mapped to HTTP statuses by the API layer:
  PaymentNotFoundError          -> 404
  IdempotencyConflictError      -> 409
  InvalidStateTransitionError   -> 409
  ConcurrencyError              -> 409
  TransactionNotFoundError      -> 404
  AccountNotFoundError          -> 404
"""
from uuid import UUID


class TransactionNotFoundError(Exception):
    def __init__(self, transaction_id: UUID) -> None:
        super().__init__(f"transaction {transaction_id} not found")
        self.transaction_id = transaction_id


class AccountNotFoundError(Exception):
    def __init__(self, account_id: UUID) -> None:
        super().__init__(f"account {account_id} not found")
        self.account_id = account_id


class PaymentServiceError(Exception):
    """Base for service-layer errors."""


class PaymentNotFoundError(PaymentServiceError):
    def __init__(self, payment_id: UUID) -> None:
        super().__init__(f"payment {payment_id} not found")
        self.payment_id = payment_id


class IdempotencyConflictError(PaymentServiceError):
    def __init__(self, idempotency_key: str) -> None:
        super().__init__(
            f"idempotency key {idempotency_key!r} already used with different payload"
        )
        self.idempotency_key = idempotency_key


class InvalidStateTransitionError(PaymentServiceError):
    def __init__(
        self,
        payment_id: UUID,
        current: str,
        attempted: str,
        entity_type: str = "payment",
    ) -> None:
        super().__init__(
            f"cannot {attempted} {entity_type} {payment_id} in status {current!r}"
        )
        self.payment_id = payment_id
        self.current = current
        self.attempted = attempted


class ConcurrencyError(PaymentServiceError):
    def __init__(self, payment_id: UUID) -> None:
        super().__init__(
            f"concurrent modification of payment {payment_id}; retry"
        )
        self.payment_id = payment_id


class BudgetNotFoundError(Exception):
    def __init__(self, budget_id: UUID) -> None:
        super().__init__(f"budget {budget_id} not found")
        self.budget_id = budget_id


class BudgetPeriodInvalidError(PaymentServiceError):
    def __init__(self, period_start: str, period_end: str) -> None:
        super().__init__(
            f"period_end ({period_end}) must not be before period_start ({period_start})"
        )
        self.period_start = period_start
        self.period_end = period_end


class DuplicateBudgetError(PaymentServiceError):
    def __init__(self, period_start: str, period_end: str) -> None:
        super().__init__(
            f"budget already exists for period {period_start} to {period_end}"
        )
        self.period_start = period_start
        self.period_end = period_end


class BudgetHasNoLinesError(PaymentServiceError):
    def __init__(self, budget_id: UUID) -> None:
        super().__init__(
            f"budget {budget_id} has no budget lines; cannot calculate variance"
        )
        self.budget_id = budget_id


class ReconcileToleranceError(PaymentServiceError):
    """Raised when |txn.amount| - payment.amount > RECONCILE_TOLERANCE_CENTS."""
    def __init__(self, txn_amount: int, payment_amount: int, tolerance_cents: int) -> None:
        diff = abs(abs(txn_amount) - payment_amount)
        super().__init__(
            f"reconciliation tolerance exceeded: "
            f"transaction amount {abs(txn_amount)} vs payment amount {payment_amount} "
            f"(diff {diff} > tolerance {tolerance_cents})"
        )
        self.txn_amount = txn_amount
        self.payment_amount = payment_amount
        self.tolerance_cents = tolerance_cents


class InsufficientHistoryError(PaymentServiceError):
    """Raised when transaction history lacks ≥ 30 distinct posted_at days for forecasting."""
    def __init__(self, distinct_days: int = 0) -> None:
        super().__init__(
            f"need ≥ 30 distinct days of transaction history for forecast, got {distinct_days}"
        )
        self.distinct_days = distinct_days


class ForecastNotFoundError(Exception):
    def __init__(self, forecast_id: UUID) -> None:
        super().__init__(f"forecast {forecast_id} not found")
        self.forecast_id = forecast_id


class CloseRunNotFoundError(Exception):
    def __init__(self, close_run_id: UUID) -> None:
        super().__init__(f"close run {close_run_id} not found")
        self.close_run_id = close_run_id
