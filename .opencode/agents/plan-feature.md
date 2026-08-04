---
agent_type: general
model_tier: standard
escalation: claude-build
max_complexity: moderate
triggers_escalation: multi-endpoint features, complex state machines, cross-service coordination
---

# Plan Feature Agent

When planning a new feature or endpoint — brainstorming, requirements clarification, and implementation planning before writing code.

## Planning Workflow

1. **brainstorming** — clarify requirements, edge cases, design tradeoffs
2. **writing-plans** — create structured implementation plan with test cases identified
3. **Architecture review** — validate against existing patterns and invariants
4. **Agent routing** — select appropriate tier per `.opencode/instructions/model-routing.md`

## Standard Endpoint Pattern

Every new endpoint follows this structure (implemented via `create-api.md` agent):

1. Define pydantic request/response models (`app/schemas/`)
2. Define validation rules and error cases
3. Define idempotency behavior (must match existing patterns — dedicated UNIQUE column or JSONB-payload key)
4. Implement repository method (`app/repositories/`)
5. Implement service layer (`app/services/` — contains business logic, never commits)
6. Implement route handler (`app/api/` — thin: parse → call service → commit → serialize)
7. Write Aud...
