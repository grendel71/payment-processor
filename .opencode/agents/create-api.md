When building APIs:

1. define entities
2. define request/response schemas
3. define validation rules
4. define errors
5. implement incrementally
6. add tests
7. explain edge cases

## Known Pitfalls

- **Audit event_type**: calling `create_generic` with an `event_type` string not in `AuditEventType` enum raises `ValueError`. Always extend the enum AND add an `ALTER TYPE` migration before calling `create_generic`.
- **Idempotency**: endpoints without a natural idempotency-key column (e.g., variance analysis) can store the key in `AuditEvent.payload` and query via `jsonb_extract_path_text`.
- **Duplicate-category budget lines**: were initially allowed; fixed by adding `UNIQUE(budget_id, category)` constraint + Pydantic validator.

