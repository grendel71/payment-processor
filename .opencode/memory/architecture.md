# Architecture

## Registered API Routers (app/main.py)

Eight router modules registered in `create_app()`:

1. **health** (`app.api.health`) — liveness/readiness probes
2. **payments** (`app.api.payments`) — payment creation and lifecycle
3. **transactions** (`app.api.transactions`) — transaction CRUD and listing
4. **reconcile** (`app.api.reconcile`) — match transactions to payments
5. **budgets** (`app.api.budgets`) — budget + budget-line management
6. **variance** (`app.api.variance`) — variance analysis between budget and actuals
7. **close** (`app.api.close`) — month-end close workflow (state machine)
8. **forecasts** (`app.api.forecasts`) — financial projections

## Data Flow (actual routes)

```
POST   /payments              → create payment
POST   /payments/{id}/settle  → trigger settlement
GET    /payments/{id}         → get payment
POST   /transactions          → create transaction
GET    /transactions          → list transactions
POST   /reconcile             → match transaction to payment
POST   /budgets               → create budget (with lines)
GET    /budgets/{id}          → get budget
POST   /budgets/{id}/finalize → finalize budget
POST   /variance              → run variance analysis
POST   /close                 → create close run
POST   /close/{id}/transition → advance close run state
POST   /close/{id}/finalize   → finalize close run
POST   /forecasts             → create forecast
GET    /forecasts/{id}        → get forecast
GET    /health                → health check
GET    /metrics               → Prometheus metrics
```

## Stretch Items (not yet implemented)

- **FRED API integration** — stretch; not yet implemented
- **Plaid actual sync** — stub only; not yet implemented
- **Webhook from Sprint 1** — not yet implemented
- **Grafana dashboard** — not yet implemented
- **AWS EKS module** — not yet implemented

## Infrastructure Review Checklist

- IAM
- Terraform
- Kubernetes
- Docker
- Secrets

Check for:
- hardcoded secrets
- public exposure
- insecure containers
- over-permissioned IAM
