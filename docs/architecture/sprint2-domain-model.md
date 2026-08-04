# Sprint 2 Domain Model — Finance Ops

Rendered from `.opencode/memory/domain-model.md`. That file is the source
of truth; update it first, then regenerate this diagram.

```mermaid
erDiagram
    ACCOUNT ||--o{ TRANSACTION : has
    BUDGET ||--o{ BUDGET_LINE : contains
    BUDGET ||--o{ VARIANCE_ALERT : flags
    PAYMENT ||--o| TRANSACTION : "reconciles to"
    CLOSE_RUN ||--o{ AUDIT_EVENT : "logs"
    FORECAST ||--o{ AUDIT_EVENT : "logs"

    ACCOUNT {
        uuid id PK
        string name
        string type
    }
    TRANSACTION {
        uuid id PK
        uuid account_id FK
        string source "payments-api | plaid | manual"
        string external_id
        int amount "integer cents, negative = outflow"
        string currency
        string category
        string status "pending | reconciled | unmatched"
        datetime posted_at
        uuid payment_id FK "nullable, set on reconcile"
        datetime matched_at "nullable, timestamp of match"
    }
    BUDGET {
        uuid id PK
        date period_start
        date period_end
        string idempotency_key "unique, VARCHAR 64"
        string status "active | finalized"
    }
    BUDGET_LINE {
        uuid id PK
        uuid budget_id FK
        string category
        int amount_cents
        datetime created_at
    }
    VARIANCE_ALERT {
        uuid id PK
        uuid budget_id FK
        string category
        string severity "info | warning | critical"
        int actual_cents
        int budget_cents
        decimal pct_variance
    }
    CLOSE_RUN {
        uuid id PK
        string period "YYYY-MM, unique"
        string status "open | reconciling | reviewing | finalized | failed"
        int unmatched_count
        json report_json
        datetime created_at
        datetime updated_at
    }
    FORECAST {
        uuid id PK
        string idempotency_key "unique, VARCHAR 64"
        int horizon_days
        int projected_balance_cents
        json assumptions "list of strings"
        datetime created_at
    }
    AUDIT_EVENT {
        uuid id PK
        string entity_type
        uuid entity_id
        string event_type
        json payload
        datetime created_at
    }
```

## Status Lifecycles

### Transaction

```mermaid
stateDiagram-v2
    direction LR
    state Transaction {
        [*] --> pending
        pending --> reconciled
        pending --> unmatched
    }
```

### CloseRun

```mermaid
stateDiagram-v2
    direction LR
    state CloseRun {
        [*] --> open
        open --> reconciling
        reconciling --> reviewing : unmatched <= threshold
        reconciling --> failed
        reviewing --> finalized : idempotent finalize
        reviewing --> failed
    }
```

### Budget

```mermaid
stateDiagram-v2
    direction LR
    state Budget {
        [*] --> active
        active --> finalized
    }
```

## Invariants (enforced in Sprint 2 implementation)

- Amounts always integer cents; negative = outflow
- Transactions immutable after `status=reconciled` (mutation → 409)
- Budget lines frozen after period finalized (mutation → 409)
- Every state change writes an `AuditEvent`
- Close finalize idempotent per period; blocked while `unmatched_count > threshold` (CLOSE_UNMATCHED_THRESHOLD, default 5)
- Reconciliation tolerance via `RECONCILE_TOLERANCE_CENTS` (default 0); exceed → 422
- Variance flagged at `|actual - budget| / budget > 0.10`; severity info < 15% ≤ warning ≤ 25% < critical
- Forecast immutable once written (no update path, no `updated_at` column)
- `AuditEventType` enum values: `payment_created`, `settlement_initiated`, `settlement_succeeded`, `settlement_failed`, `transaction_created`, `budget_created`, `variance_analysis`, `transaction_reconciled`, `close_run_transitioned`, `close_run_finalize_failed`, `close_run_finalized`, `forecast_created`
