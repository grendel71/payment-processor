# Payments Domain Model

## Entities

- **Account** — named ledger sub-division; owns Transactions
- **Payment** — payment instruction (idempotent, settlement-tracked)
- **Transaction** — categorized money movement (source: payments-api | plaid | manual)
  - **payment_id** (nullable FK to payments) — links reconciled transaction to its payment
  - **matched_at** (nullable datetime) — timestamp of reconciliation match
- **LedgerEntry** — immutable debit/credit record
- **SettlementJob** — tracks settlement lifecycle for a payment
- **Budget** — period-scoped spending plan with idempotency_key (unique, VARCHAR 64)
- **BudgetLine** — per-category line item (UNIQUE(budget_id, category), amount_cents > 0)
  - **created_at** — timestamp for ordered retrieval
- **VarianceAlert** — flag when actual spending deviates from budget
- **CloseRun** — month-end close process (YYYY-MM period, unique)
  - Fields: id (UUID PK), period (VARCHAR 7, unique), status (CloseRunStatus), unmatched_count (int), report_json (nullable JSON), created_at, updated_at
- **Forecast** — point-in-time projection; immutable once written
  - Fields: id (UUID PK), idempotency_key (VARCHAR 64, unique), horizon_days (int), projected_balance_cents (int), assumptions (JSON list), created_at
- **AuditEvent** — mandatory event for every state change

## Statuses

### Payment
- pending → settled | failed

### Transaction
- pending → reconciled | unmatched

### Budget
- active → finalized

### CloseRun
- open → reconciling → reviewing → finalized (happy path)
- open → reconciling → failed
- reviewing → failed
- finalized and failed are terminal states

## AuditEvent Type Values

All current `event_type` values from `AuditEventType` enum:
- `payment_created`
- `settlement_initiated`
- `settlement_succeeded`
- `settlement_failed`
- `transaction_created`
- `budget_created`
- `variance_analysis`
- `transaction_reconciled`
- `close_run_transitioned`
- `close_run_finalize_failed`
- `close_run_finalized`
- `forecast_created`

## Reconciliation Rules

- Reconciliation matches a Payment (positive amount) to a Transaction (negative amount = outflow) by comparing `|txn.amount|` to `payment.amount`
- Tolerance controlled by `RECONCILE_TOLERANCE_CENTS` env var (default: 0)
- When `|txn.amount| - payment.amount > RECONCILE_TOLERANCE_CENTS`, reconciliation is rejected with HTTP 422
- Reconciled transactions become immutable (mutation returns 409)

## CloseRun Rules

- Period uniqueness enforced: one close run per YYYY-MM period
- Threshold controlled by `CLOSE_UNMATCHED_THRESHOLD` env var (default: 5)
- Auto-advance on create: OPEN → RECONCILING → REVIEWING if `unmatched_count <= threshold`
- External `POST /close/{id}/transition` respects the same threshold gate
- Finalize is idempotent per period; blocked while `unmatched_count > threshold`
- `finalize_failed` is written as a `CLOSE_RUN_FINALIZE_FAILED` audit event, not a separate state transition event type

## Rules (Global)

- idempotency required (idempotency_key on Budget, Transaction, Payment, Forecast)
- ledger immutable (LedgerEntry once written is never updated)
- audit events mandatory
- amounts always integer cents; negative = outflow
- variance flagged at `|actual - budget| / budget > 0.10`; severity info < 15% ≤ warning ≤ 25% < critical
