"""Deterministic template-based hypothesis generation for flagged variance categories.

This module is a placeholder for the eventual LLM/FRED enrichment layer.
The plan explicitly states: "LLM/FRED enrichment is a stretch behind an
interface."  For now, we use deterministic heuristics.

Recurring-vs-new heuristic
===========================
Since this is template-based (not real AI), we use a simple, defensible,
testable rule:

  - If the category has **3 or more** outflow transactions (amount < 0) in
    the budget period, the pattern is considered **recurring**.
  - If the category has **1–2** outflow transactions, the pattern is
    considered **isolated / a one-time event**.

This heuristic is clearly documented so tests can assert on the keyword
presence in the generated hypothesis text.

Top-3 transactions
===================
We select the top 3 outflow transactions for the category by absolute
amount (largest first), and cite their posted dates in the hypothesis.
"""
from decimal import Decimal

from app.models.enums import VarianceSeverity
from app.models.transaction import Transaction


def _txn_amount_display(amount_cents: int) -> str:
    """Format an absolute cent amount into a concise dollar display string.

    Example: 155250000 → "1,552,500.00"
    """
    dollars = abs(amount_cents) / 100
    # Format with comma separators and two decimal places, then strip
    # trailing zeros (and dot) for financial-readability.
    formatted = f"{dollars:,.2f}"
    return formatted


def _txn_date_short(posted_at) -> str:
    """Format a datetime/date as 'Mon DD' (e.g. 'Jul 15')."""
    return posted_at.strftime("%b %d")


def generate_hypothesis(
    *,
    category: str,
    severity: VarianceSeverity,
    budget_cents: int,
    actual_cents: int,
    pct_variance: Decimal,
    category_transactions: list[Transaction],
) -> str:
    """Produce a 2-3 sentence hypothesis string about a flagged category's variance.

    Args:
        category: The budget line category name.
        severity: The VarianceSeverity for this flag (info/warning/critical).
        budget_cents: Budgeted amount in cents.
        actual_cents: Actual spend in cents (absolute value of outflows).
        pct_variance: Decimal fraction (e.g. Decimal('0.15') for 15%).
        category_transactions: All outflow transactions for this category
            within the budget period (unfiltered; this function sorts by
            abs(amount) and takes the top 3).

    Returns:
        A human-readable hypothesis string citing the top transactions and
        the recurring/isolated pattern classification.
    """
    # Filter to outflows only, sort by |amount| descending
    outflows = [t for t in category_transactions if t.amount < 0]
    outflows.sort(key=lambda t: abs(t.amount), reverse=True)
    top3 = outflows[:3]

    # --- Recurring-vs-isolated heuristic ---
    if len(outflows) >= 3:
        pattern = "recurring"
        pattern_clause = "The number of transactions suggests this is a recurring spend pattern."
    elif len(outflows) >= 1:
        pattern = "isolated"
        pattern_clause = "This appears to be an isolated or one-time overrun."
    else:
        pattern = "no_data"
        pattern_clause = "No outflow transactions were found for this category in the period."

    # --- Percentage and severity ---
    pct = round(float(pct_variance) * 100, 1)  # e.g. 15.0
    direction = "exceeded" if actual_cents > budget_cents else "underspent"
    pct_str = f"{pct:.1f}%" if pct == int(pct) else f"{pct}%"
    severity_str = severity.value

    # --- Top transaction citations ---
    if top3:
        parts = []
        for txn in top3:
            date_str = _txn_date_short(txn.posted_at)
            amt_str = _txn_amount_display(txn.amount)
            parts.append(f"${amt_str} on {date_str}")
        if len(parts) == 1:
            citation = f"driven primarily by a transaction of {parts[0]}"
        elif len(parts) == 2:
            citation = f"driven by transactions of {parts[0]} and {parts[1]}"
        else:
            citation = (
                f"driven by transactions of {parts[0]}, {parts[1]}, "
                f"and {parts[2]}"
            )
    else:
        citation = "with no outflow transactions identified in the period"

    # --- Compose final hypothesis ---
    hypothesis = (
        f"{category.capitalize()} {direction} budget by {pct_str} ({severity_str} severity) "
        f"{citation}. {pattern_clause}"
    )
    return hypothesis
