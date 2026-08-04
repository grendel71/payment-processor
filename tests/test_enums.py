"""Tests for domain enums."""

from app.models.enums import (
    AuditEventType,
    BudgetStatus,
    CloseRunStatus,
    LedgerEntryType,
    PaymentStatus,
    VarianceSeverity,
)


def test_payment_status_values() -> None:
    assert PaymentStatus.PENDING == "pending"
    assert PaymentStatus.SETTLED == "settled"
    assert PaymentStatus.FAILED == "failed"


def test_ledger_entry_type_values() -> None:
    assert LedgerEntryType.DEBIT == "debit"
    assert LedgerEntryType.CREDIT == "credit"
    assert set(e.value for e in LedgerEntryType) == {"debit", "credit"}


def test_audit_event_type_values() -> None:
    assert AuditEventType.PAYMENT_CREATED == "payment_created"
    assert AuditEventType.SETTLEMENT_INITIATED == "settlement_initiated"
    assert AuditEventType.SETTLEMENT_SUCCEEDED == "settlement_succeeded"
    assert AuditEventType.SETTLEMENT_FAILED == "settlement_failed"
    assert AuditEventType.TRANSACTION_CREATED == "transaction_created"
    assert AuditEventType.BUDGET_CREATED == "budget_created"
    assert AuditEventType.VARIANCE_ANALYSIS == "variance_analysis"
    assert AuditEventType.TRANSACTION_RECONCILED == "transaction_reconciled"
    assert AuditEventType.CLOSE_RUN_TRANSITIONED == "close_run_transitioned"
    assert AuditEventType.CLOSE_RUN_FINALIZE_FAILED == "close_run_finalize_failed"
    assert AuditEventType.CLOSE_RUN_FINALIZED == "close_run_finalized"
    assert AuditEventType.FORECAST_CREATED == "forecast_created"
    assert set(e.value for e in AuditEventType) == {
        "payment_created",
        "settlement_initiated",
        "settlement_succeeded",
        "settlement_failed",
        "transaction_created",
        "budget_created",
        "variance_analysis",
        "transaction_reconciled",
        "close_run_transitioned",
        "close_run_finalize_failed",
        "close_run_finalized",
        "forecast_created",
    }


def test_budget_status_values() -> None:
    assert BudgetStatus.ACTIVE == "active"
    assert BudgetStatus.FINALIZED == "finalized"
    assert set(e.value for e in BudgetStatus) == {"active", "finalized"}


def test_variance_severity_values() -> None:
    assert VarianceSeverity.INFO == "info"
    assert VarianceSeverity.WARNING == "warning"
    assert VarianceSeverity.CRITICAL == "critical"
    assert set(e.value for e in VarianceSeverity) == {"info", "warning", "critical"}


def test_close_run_status_values() -> None:
    assert CloseRunStatus.OPEN == "open"
    assert CloseRunStatus.RECONCILING == "reconciling"
    assert CloseRunStatus.REVIEWING == "reviewing"
    assert CloseRunStatus.FINALIZED == "finalized"
    assert CloseRunStatus.FAILED == "failed"
    assert set(e.value for e in CloseRunStatus) == {
        "open",
        "reconciling",
        "reviewing",
        "finalized",
        "failed",
    }


def test_enums_are_string_enum() -> None:
    from enum import Enum

    for enum_cls in (
        PaymentStatus,
        LedgerEntryType,
        AuditEventType,
        BudgetStatus,
        CloseRunStatus,
        VarianceSeverity,
    ):
        assert issubclass(enum_cls, str)
        assert issubclass(enum_cls, Enum)


def test_db_module_exposes_base_engine_sessionlocal_get_db() -> None:
    from app.db import Base, engine, SessionLocal, get_db

    assert Base is not None
    assert engine is not None
    assert SessionLocal is not None
    assert callable(get_db)
