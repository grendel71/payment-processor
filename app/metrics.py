"""Finance-ops business metrics — central registry.

All business-level Prometheus metrics are defined here so that:
1. Label pre-registration happens exactly once at import time.
2. Every service imports from a single source of truth.
3. Dashboards and alerts can reference stable metric names.

Label pre-registration rationale:
    Labeled counters export nothing until .labels() is first called for
    a given label value. This means brand-new processes show zero until
    the first event occurs — breaking dashboards that assert metric
    existence on fresh scrape. Pre-registering labels ensures zero-state
    visibility immediately after startup.
"""

from prometheus_client import Counter as PromCounter, Gauge

# ---------------------------------------------------------------------------
# Transaction ingestion — Counter with source label
# ---------------------------------------------------------------------------
transactions_ingested_total = PromCounter(
    "transactions_ingested_total",
    "Total transactions ingested (manual, plaid, payments-api).",
    ["source"],
)

# ---------------------------------------------------------------------------
# Reconciliation — Counter (no labels)
# ---------------------------------------------------------------------------
transactions_reconciled_total = PromCounter(
    "transactions_reconciled_total",
    "Total transactions successfully matched to a payment.",
)

# ---------------------------------------------------------------------------
# Close runs — Counter with status label
# ---------------------------------------------------------------------------
close_runs_total = PromCounter(
    "close_runs_total",
    "Total close-run state transitions.",
    ["status"],
)

# ---------------------------------------------------------------------------
# Variance alerts — Counter with severity label
# ---------------------------------------------------------------------------
variance_alerts_total = PromCounter(
    "variance_alerts_total",
    "Total variance alerts flagged.",
    ["severity"],
)

# ---------------------------------------------------------------------------
# Unmatched backlog — Gauge with dynamic period label
# ---------------------------------------------------------------------------
# Gauges with dynamic labels (e.g. period=2026-07, 2026-08, ...) should NOT
# be pre-registered; the set of possible periods is unbounded and unknown at
# startup.  First-write registration (via .labels(period=...).set(count)) is
# sufficient — the gauge child will be exported immediately after the first
# .set() call.  Alerts that test for metric existence should check for
# close_unmatched_transactions (the metric name) rather than a specific
# period label value, since the series may not appear until a close run
# has been created.
close_unmatched_transactions = Gauge(
    "close_unmatched_transactions",
    "Number of unmatched transactions for a given close period.",
    ["period"],
)

# ---------------------------------------------------------------------------
# Pre-register label children for zero-state visibility
# ---------------------------------------------------------------------------
transactions_ingested_total.labels(source="manual")
transactions_ingested_total.labels(source="plaid")
transactions_ingested_total.labels(source="payments-api")

# transactions_reconciled_total has no labels -- always exported at 0, no pre-reg needed

close_runs_total.labels(status="finalized")
close_runs_total.labels(status="failed")

variance_alerts_total.labels(severity="info")
variance_alerts_total.labels(severity="warning")
variance_alerts_total.labels(severity="critical")
