---
agent_type: claude-build
model_tier: escalation
escalation: N/A (already at highest tier)
max_complexity: complex
---

# Plan Architecture Agent

When designing or reviewing architecture for the finance-ops platform.

## Architecture Principles

- **Layering**: Repository → Service → Schema → API (thin routes). All SQL in repositories only; services orchestrate; API routes parse/commit/serialize.
- **State machines**: Explicit transition tables (immutable dict), validated before mutation, `InvalidStateTransitionError` → 409.
- **Audit trail**: Every mutating operation writes an `AuditEvent` via `create_generic` in the same DB transaction.
- **Idempotency**: `Idempotency-Key` header required on all POST/PUT. Dedicated `UNIQUE` DB column for persistent entities; JSONB-payload key for analysis operations.
- **Amounts**: Integer cents always (negative = outflow). `Decimal` for ratios/pct_variance; `float` only at API serialization boundary.
- **No hardcoded secrets**: All credentials via env/SOPS. Never in repo, never in logs.
- **Immutability**: Reconciled transactions, finalized close runs, and finalized budgets reject mutation → 409.

## Design Checklist

1. Define domain model (entities, relationships, invariants, status lifecycles)
2. Define API contract (request/response shapes, status codes, idempotency semantics)
3. Define data flow (which services call which repositories, transaction boundaries)
4. Identify cross-cutting concerns (audit events, metrics, idempotency, error mapping)
5. Assess risks (concurrency, data integrity, upstream dependencies)

## Known Pitfalls

- **Circular model imports**: Budget ↔ VarianceAlert forward references need explicit `__init__.py` import order (VarianceAlert before Budget).
- **`ondelete` semantics**: Audit-trail evidence uses `RESTRICT`; pure-composition children use `CASCADE`. VarianceAlert was initially CASCADE, corrected to RESTRICT.
- **JSONB idempotency keys**: No DB-level uniqueness constraint — acceptable under single-transaction commit protection, but concurrent requests remain a theoretical race.
