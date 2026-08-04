# Model Routing Guide

How to select the right subagent type and model tier for each task.

## Model Tiers

| Tier | subagent_type | Model | Best For |
|------|--------------|-------|----------|
| **Escalation** | `claude-build` | Claude | State machines, architecture decisions, security reviews, multi-system coordination |
| **Standard** | `general` | Standard | Multi-step implementation, moderate complexity, 2-3 file changes, spec compliance reviews |
| **Primary** | `build` | DeepSeek V4 | Single-file implementation, mechanical tasks, well-specified changes, test writing |
| **Exploration** | `explore` | Fast | Codebase search, file discovery, pattern matching |

## Task-to-Agent Mapping

### Implementation Tasks

| Task | Agent File | subagent_type | When to Escalate |
|------|-----------|--------------|------------------|
| Standard endpoint (single file) | `create-api.md` | `build` | Multi-file coordination, new architectural patterns → `claude-build` |
| Standard endpoint (multi-file) | `create-api.md` | `general` | Cross-cutting concerns, state machines → `claude-build` |
| Model + migration | N/A | `build` | New FK relationships that may conflict with existing schema → `general` |
| Variance analysis | `variance-analysis.md` | `build` | FRED data integration, AI hypothesis quality → `claude-build` |
| Close workflow (state machine) | N/A | `claude-build` | N/A (already highest tier) |
| Docker/Infra config | N/A | `build` | Security-sensitive infrastructure → `claude-build` |

### Review Tasks

| Task | Agent File | subagent_type |
|------|-----------|--------------|
| Code quality review (simple) | N/A | `general` |
| Code quality review (complex/state machine) | N/A | `claude-build` |
| Spec compliance review | N/A | `general` |
| Security review | `security-review.md` | `claude-build` |

### Documentation Tasks

| Task | Agent File | subagent_type |
|------|-----------|--------------|
| Knowledge base curation | `plan-architecture.md` | `claude-build` |
| Feature planning | `plan-feature.md` | `general` |
| Test planning / audit matrices | N/A | `build` |

## Escalation Rules

1. **Start at the recommended tier.** Don't escalate preemptively.
2. **Escalate when stuck.** If the agent reports BLOCKED or NEEDS_CONTEXT, re-dispatch with a more capable model.
3. **Escalate on complexity signals:**
   - Touches 4+ files → `build` → `general`
   - Introduces new state machine → `general` → `claude-build`
   - Cross-service coordination → always `claude-build`
4. **Preserve context on escalation.** Include: what was attempted, which files changed, what decision is needed.

---

## Validation Log (Sprint 2, Days 2-7 — empirical)

### `build` (DeepSeek V4) — Primary Tier

**Dispatched:** ~15 tasks across Days 3-6
**Success rate:** 14/15 completed successfully
**Task types:** Model creation + migrations, simple endpoint implementation, test writing, CI pipeline creation, documentation generation, compliance review fixes
**Escalations:** 1 — idempotency-key-in-payload design for variance/analyze endpoint needed design clarification (genuine ambiguity, not model failure). Resolved by providing explicit design guidance.
**Assessment:** Highly effective for well-specified, mechanical tasks. Struggles with open-ended design decisions. Provide complete context (file contents, patterns to follow, exact expected behavior) for best results.

### `general` (Standard) — Standard Tier

**Dispatched:** ~6 tasks across Days 3-5
**Success rate:** 4/6 completed, 2 empty/stalled results (retried successfully with `build`)
**Task types:** Spec compliance reviews, moderate complexity implementation planning
**Assessment:** Reliable for code inspection and spec-to-implementation verification. Less consistent for implementation tasks — prefer `build` or `claude-build` for implementation, reserve `general` for review tasks.

### `claude-build` (Claude) — Escalation Tier

**Dispatched:** 5 tasks across Days 3-4
**Success rate:** 4/5 completed, 1 empty result (timeout/stall)
**Task types:** CloseRun state machine design, close run API endpoints, Day 7 knowledge base curation, code quality reviews for complex changes
**Assessment:** Only tier capable of state machine design and multi-system coordination. Use sparingly (cost/speed) but without hesitation when the task involves state machines, architecture decisions, or cross-cutting concerns. Critical for Day 4 (the sprint's flagged escalation day).

### `explore` — Exploration Tier

**Not formally dispatched** in Sprint 2 (codebase is small enough for direct file reads and grep). Anticipated effective for large-codebase search/discovery tasks.

### Tier Adjustment Recommendations

Based on Sprint 2 empirical evidence:
- **Keep `build` as primary** for endpoints, models, tests, migrations — broad success
- **Keep `claude-build` for state machines and architecture** — irreplaceable
- **Use `general` primarily for review tasks** not implementation — implementation tasks were less consistent
- **Try smaller prompt sizes** for `claude-build` — the one empty result may have been due to prompt size
