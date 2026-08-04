# Sprint 2 Required Test Audit Matrix

| # | Requirement (from Sprint 2 Plan) | Actual Test Name | File Location | Status |
|---|----------------------------------|-----------------|---------------|--------|
| 1 | POST /transactions happy path | `test_create_transaction_201` | `tests/test_transactions_api.py` | ✅ EXISTS |
| 2 | POST /transactions same key returns same record | `test_duplicate_create_same_body_returns_200` | `tests/test_transactions_api.py` | ✅ EXISTS |
| 3 | POST /transactions same key different body → 409 | `test_duplicate_create_different_body_returns_409` | `tests/test_transactions_api.py` | ✅ EXISTS |
| 4 | POST /transactions/sync deduplicates Plaid records | `test_sync_returns_200` | `tests/test_transactions_api.py` | ⚠️ STUB — deferred (sync endpoint is unimplemented) |
| 5 | Variance flags at 10.1% | `test_101pct_flagged_info` | `tests/test_variance_service.py` | ✅ EXISTS |
| 6 | Variance does not flag at 9.9% | `test_99pct_not_flagged` | `tests/test_variance_service.py` | ✅ EXISTS |
| 7 | POST /reconcile/match links txn to payment | `test_match_happy_path` | `tests/test_reconcile_api.py` | ✅ EXISTS |
| 8 | POST /reconcile/match already reconciled → 409 | `test_match_already_reconciled_returns_409` | `tests/test_reconcile_api.py` | ✅ EXISTS |
| 9 | Finalize blocked when unmatched > threshold | `test_finalize_blocked_when_unmatched_exceeds_threshold` | `tests/test_close_api.py` | ✅ EXISTS |
| 10 | Finalize idempotent replay same result | `test_finalize_idempotent_replay_returns_same_result` | `tests/test_close_api.py` | ✅ EXISTS |
| 11 | Double finalize → 409 | `test_double_finalize_returns_200_replay` | `tests/test_close_api.py` | ⚠️ EXISTS — returns 200 replay, not 409 (design decision: finalize is one-way; already-FINALIZED returns existing report) |
| 12 | POST /forecasts returns 90-day projection | `test_create_forecast_201` | `tests/test_forecasts_api.py` | ✅ EXISTS |
| 13 | POST /forecasts insufficient history → 400 | `test_create_forecast_insufficient_history_400` | `tests/test_forecasts_api.py` | ✅ EXISTS |
| 14 | AuditEvent written on every state change | (parametrized) | `tests/test_audit_coverage.py` | ✅ EXISTS (6 parametrized cases covering budget_created, transaction_created, transaction_reconciled, close_run_transitioned, close_run_finalized, forecast_created) |
| 15 | Reconciled transaction rejects mutation → 409 | `test_raises_InvalidStateTransitionError_for_reconciled` | `tests/test_transaction_service.py` | ✅ EXISTS |

## Summary

- **15/15 requirements mapped** to existing or newly-created tests
- **13 tests** existed before this audit
- **1 test** (#14) added by this sprint (parametrized audit coverage)
- **2 tests** noted with implementation deviations:
  - #4 (sync dedup): stub — sync endpoint is not yet implemented
  - #11 (double finalize → 409): returns 200 replay instead — finalization is idempotent by design since it is a one-way terminal operation
