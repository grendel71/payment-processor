When debugging CloseRun workflow issues:

1. verify the close run exists and note its current status
2. check the audit trail for transition history
3. verify unmatched_count against CLOSE_UNMATCHED_THRESHOLD
4. confirm the requested transition is legal per the transition table
5. check for concurrent transitions (409 InvalidStateTransitionError)

## Transition Table (from `app/services/close_run.py`)

```
OPEN        -> {RECONCILING}
RECONCILING -> {REVIEWING, FAILED}
REVIEWING   -> {FINALIZED, FAILED}
FINALIZED   -> {} (terminal)
FAILED      -> {} (terminal)
```

This must match `app/services/close_run.py` lines 24-31 EXACTLY. Re-read the source before debugging any transition issue — do not rely on memory.

## Known Pitfalls

- **finalize_failed** is written as a `CLOSE_RUN_FINALIZE_FAILED` audit event when threshold blocks finalization; it is NOT a separate event type for state transitions. The close run stays in REVIEWING.
- **Threshold check**: `RECONCILING -> REVIEWING` is gated by `unmatched_count <= CLOSE_UNMATCHED_THRESHOLD`. If blocked, the close run stays in RECONCILING (or moves to FAILED via explicit transition).
- **Auto-advance on create**: `create_close_run()` automatically advances OPEN→RECONCILING and (if under threshold) RECONCILING→REVIEWING. Inspect the returned entity's status, not the input.
