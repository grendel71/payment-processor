## Sprint 2 Security Review

### Summary
3 findings: 0 critical, 2 medium, 1 low

### Prior verification
- Gitleaks full-history scan: 0 real secrets (1 false positive)
- SOPS-encrypted secrets in k8s/secret.yaml
- .env.example uses placeholders only

### Checklist results

#### 1. Input validation
- All POST requests use pydantic models with type + constraint validation ✅
- `TransactionCreate.amount` enforces non-zero via `_amount_not_zero` validator
- `BudgetLineCreate.amount_cents` enforces `> 0` via `_amount_positive` validator
- `PaymentCreate.amount` uses `Field(gt=0)` ✅
- `CloseRunCreateRequest.period` uses `pattern=r"^\d{4}-\d{2}$"` ✅
- `ForecastCreate.horizon_days` uses `Field(ge=1, le=365)` ✅
- BudgetCreate validates non-empty lines and unique categories ✅
- No raw SQL calls with user input — only `text("SELECT 1")` in health check ✅

#### 2. Idempotency
- Header length enforced 1-64 chars in `get_idempotency_key` dependency ✅
- DB-level unique constraints back all idempotency keys:
  - `uq_account_idempotency` on transactions (account_id, idempotency_key) ✅
  - `uq_merchant_idempotency` on payments (merchant_id, idempotency_key) ✅
  - `idempotency_key` unique=True on budgets ✅
  - `idempotency_key` unique=True on forecasts ✅
- No idempotency keys appear in any logger call ✅

#### 3. Secrets
- `.env.example` has placeholder values only ✅
- `k8s/secret.yaml` is fully SOPS-encrypted ✅
- No hardcoded credentials in application code ✅

#### 4. Immutability
- `_check_mutable()` in TransactionService is **service-layer only** — no PostgreSQL trigger backing it ⚠️ (see Finding 2)
- CloseRun FINALIZED/FAILED are terminal states with empty outgoing transition sets ✅
- DB append-only triggers exist for `ledger_entries` and `audit_events` via migration `20260707_2a9bc569b23c` ✅
- Forecast model has no `updated_at` column and no update path — immutable by design ✅

#### 5. Upstream/Plaid
- No `app/clients/` directory exists; Plaid integration is a stub
- `POST /transactions/sync` returns hardcoded mock data; no real Plaid call
- Stub does not set any timeouts (but makes no real network calls)
- Error messages use domain exceptions (AccountNotFoundError) — no infrastructure leakage ✅

#### 6. Logging
- No log statements include amounts, account IDs, or descriptions ✅
- Only logger call is `readyz` DB-check warning — logs exception string only ✅
- RequestIDMiddleware binds `request_id` to structlog contextvars, but the response does not include it in headers or body ⚠️ (see Finding 3)

#### 7. Audit event field scrubbing
- `transaction_created` audit payload: `{source, amount, category, status}` — no description ✅
- `transaction_reconciled` audit payload: `{payment_id, amount, matched_at}` — no description ✅

### Findings

| ID | Severity | Description | File:Line | Proposed Fix |
|----|----------|-------------|-----------|-------------|
| SEC-S2-01 | Medium | No request body size limit. FastAPI app accepts arbitrarily large request bodies, enabling resource-exhaustion DoS. | `app/main.py:42` (create_app) | Add `MaxBodySizeMiddleware` checking `Content-Length` header; default 1 MB, configurable via env var |
| SEC-S2-02 | Medium | Reconciled transactions lack DB-level immutability. The `_check_mutable()` guard is Python-only; raw SQL or future code paths could modify reconciled transactions, unlike `ledger_entries` and `audit_events` which have PostgreSQL UPDATE/DELETE triggers. | `app/services/transaction.py:34` | Add PostgreSQL trigger rejecting UPDATE/DELETE on transactions where `status = 'reconciled'`, matching existing append-only pattern |
| SEC-S2-03 | Low | Error response bodies and headers lack correlation IDs. The `RequestIDMiddleware` binds a `request_id` to structlog but neither the JSON body nor response headers include it, making client-side log correlation impossible. | `app/logging.py:48` (RequestIDMiddleware) | Set `X-Request-ID` response header in the middleware |

### Out of scope / deferred
- Plaid sync is a stub — real integration should add timeouts, retries, and credential rotation
- No authentication middleware (design choice for current sprint scope)
- CloseRun routes accept Idempotency-Key header but don't use it for idempotent deduplication

### Fixes applied

| Finding | Commit | Description |
|---------|--------|-------------|
| SEC-S2-01 | `5a99420` | Add `MaxBodySizeMiddleware` — rejects requests with `Content-Length > MAX_REQUEST_BODY_SIZE` (default 1 MB). Configurable via env var; set to 0 to disable. Test: `tests/test_body_size_limit.py` (5 tests) |
| SEC-S2-02 | `3a6ccd9` | Add PostgreSQL trigger `pp_reject_reconciled_mutation()` on `transactions` table rejecting UPDATE/DELETE where `status = 'reconciled'`. Pending/unmatched rows remain mutable. Migration: `20260804_1e5e0d527bd2`. Test: `tests/test_transaction_immutability.py` (3 tests) |
| SEC-S2-03 | `0cca046` | Set `X-Request-ID` response header in `RequestIDMiddleware`. Echoes client-supplied request IDs and returns auto-generated ones. Test: `tests/test_logging.py` (3 new tests) |

### Final verification
- Test suite: 255 passed, 0 failed, 2 warnings
- Files changed: 7 (1 doc, 2 app source, 2 test files, 1 migration, 1 test extension)
