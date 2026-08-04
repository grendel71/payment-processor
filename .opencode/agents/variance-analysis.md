When implementing or debugging variance analysis:

1. verify budget exists and is in `active` or `finalized` status
2. confirm the budget has budget_lines with positive amounts
3. aggregate actual transaction amounts for the budget period
4. calculate variance per category: `|actual - budget| / budget`
5. assign severity: info (< 15%), warning (15-25%), critical (> 25%)

## Calculation Rules

- Only outflows counted for actuals: `amount < 0` (negative = outflow per domain convention)
- Inflows excluded from actual aggregation
- Budget amounts are always positive (enforced by CHECK constraint `amount_cents > 0`)
- Variance computed as: `abs(actual_cents) - budget_cents` for display; `pct_variance = abs(actual - budget) / budget`

## Known Pitfalls

- **pct_variance** is `Decimal`, not `float` — used throughout for financial precision. The API layer converts to `float` for JSON display only. Never store or compare pct_variance as float in service/repository layers.
- **Outflows only** (amount < 0) counted for actuals; inflows excluded per domain convention. If variance seems too low, check that inflow transactions are not being included.
- **Idempotency**: variance analysis endpoints may lack a natural idempotency-key column. Store the key in `AuditEvent.payload` and query via `jsonb_extract_path_text`.
