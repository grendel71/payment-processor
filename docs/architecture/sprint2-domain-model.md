# Sprint 2 Domain Model — Finance Ops

Rendered from `.opencode/memory/domain-model.md`. That file is the source
of truth; update it first, then regenerate this diagram.

```mermaid
erDiagram
    ACCOUNT ||--o{ TRANSACTION : has
    BUDGET ||--o{ BUDGET_LINE : contains
    BUDGET ||--o{ VARIANCE_ALERT : flags
    PAYMENT ||--o| TRANSACTION : "reconciles to"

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
    }
    BUDGET {
        uuid id PK
        date period_start
        date period_end
        string status "active | finalized"
    }
    BUDGET_LINE {
        uuid id PK
        uuid budget_id FK
        string category
        int amount_cents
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
        string period "YYYY-MM"
        string status "open | reconciling | reviewing | finalized | failed"
        int unmatched_count
        json report_json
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

```mermaid
stateDiagram-v2
    direction LR
    state Transaction {
        [*] --> pending
        pending --> reconciled
        pending --> unmatched
    }
```

```mermaid
stateDiagram-v2
    direction LR
    state CloseRun {
        [*] --> open
        open --> reconciling
        reconciling --> reviewing : unmatched <= threshold
        reconciling --> failed
        reviewing --> finalized : POST finalize (idempotent)
        reviewing --> failed
    }
```

## Invariants (enforced in Sprint 2 implementation)

- Amounts always integer cents; negative = outflow
- Transactions immutable after `status=reconciled` (mutation → 409)
- Budget lines frozen after period finalized (mutation → 409)
- Every state change writes an `AuditEvent`
- Close finalize idempotent per period; blocked while `unmatched_count > 5`
- Variance flagged at `|actual - budget| / budget > 0.10`; severity info < 15% ≤ warning ≤ 25% < critical
