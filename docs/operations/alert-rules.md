# Finance-Ops Alert Rules

This document describes the three Prometheus alert rules deployed via `k8s/prometheusrule.yaml`. These alerts monitor business-level metrics defined in `app/metrics.py`.

All rules are grouped under the `finance-ops` group, namespace `paymentprocessor`.

---

## 1. CloseRunFailed

| Field | Value |
|-------|-------|
| **Severity** | page (critical) |
| **Expression** | `increase(close_runs_total{status="failed"}[1h]) > 0` |
| **For** | immediate (no `for` duration) |

**Meaning:** A close-run transitioned to `failed` status within the last hour. A failed close blocks month-end — the period cannot be finalized until the failure is resolved. This may indicate:
- Unmatched transaction backlog exceeding the threshold (default: 5).
- A manual `POST /close/runs/{id}/transition` call that set status to `failed`.
- An upstream data-availability issue.

**Runbook:**
1. Check `GET /close/runs` to identify the failed run and its period.
2. Inspect `GET /close/runs/{id}` for the `unmatched_count`.
3. If unmatched > 5: reconcile outstanding transactions via `POST /reconcile/match`, then retry the transition (`POST /close/runs/{id}/transition` with `to_status="reviewing"`).
4. If a data-availability issue (e.g. Plaid down): wait for recovery and re-create the close run (`POST /close/runs`).
5. Once the underlying issue is resolved, a new close run must be created for the period (the failed run is terminal and cannot be restarted).

---

## 2. UnmatchedBacklogHigh

| Field | Value |
|-------|-------|
| **Severity** | warning |
| **Expression** | `close_unmatched_transactions > 5 for 30m` |
| **For** | 30 minutes |

**Meaning:** The number of unreconciled transactions for a period has exceeded 5 for 30 continuous minutes. The close-run threshold gate (`CLOSE_UNMATCHED_THRESHOLD`, default 5) will block any `RECONCILING → REVIEWING` transition while this condition holds. Finalization is blocked.

**Runbook:**
1. Identify the period with the backlog: look at the metric's `period` label in `/metrics`.
2. Match remaining transactions via `POST /reconcile/match`.
3. Once the gauge drops to ≤ 5, the alert auto-resolves after the `for` window.
4. If the backlog is legitimate (end-of-month spike with expected resolution): acknowledge the alert and monitor. If it persists beyond 24h, escalate to the finance-ops on-call.

---

## 3. CriticalVarianceSpike

| Field | Value |
|-------|-------|
| **Severity** | warning |
| **Expression** | `increase(variance_alerts_total{severity="critical"}[24h]) > 3` |
| **For** | immediate |

**Meaning:** More than 3 budget categories have been flagged with `critical` severity variance (>25% deviation from budget) in the last 24 hours. This may indicate:
- A systemic spending pattern change (e.g. new SaaS contract, payroll change).
- A data quality issue (e.g. miscategorized transactions, missing budget lines).
- A legitimate budget blowout that requires CFO review.

**Runbook:**
1. Run `GET /variance/analyze` for the current budget period to see which categories are flagged.
2. For each critical category:
   - Verify the transactions contributing to the variance are correctly categorized (`GET /reconcile/unmatched?period=YYYY-MM`).
   - Check if the budget line is realistic (e.g. a $0 budget for a known recurring cost).
3. If legitimate: escalate to finance team for budget adjustment.
4. If data-quality issue: fix transaction categories or add missing budget lines, then re-run variance analysis.
5. If a one-time anomaly (e.g. annual license renewal): acknowledge and document.
