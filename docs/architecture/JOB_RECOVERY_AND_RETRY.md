# Job Recovery, Cancellation, Idempotency, and Retry

## State Machine

```text
queued ──▶ running ──▶ succeeded
  │          │
  │          ├──▶ failed ──(retry_job)──▶ queued ──▶ running
  │          │
  └──▶ cancelled ◀──┘
         │
         └──(retry_job)──▶ queued ──▶ running
```

- Terminal states for cancellation: `succeeded` and `failed` cannot be cancelled (`JobError`).
- Retryable states: only `failed` and `cancelled` jobs can be retried via `JobManager.retry_job(job_id)`.

## Idempotency

When `submit_job(..., idempotency_key=...)` is called:
1. `JobManager` queries the `jobs` table for an existing record with the same `idempotency_key`.
2. If an existing `queued`, `running`, or `succeeded` job is found, `JobManager` returns that existing `Job` without spawning a duplicate worker.
3. Failed or cancelled jobs do not block a fresh submission or explicit `retry_job`.

## Cooperative Cancellation

- `JobManager.cancel_job(job_id)` sets the in-memory `threading.Event` for the running job and updates SQLite `status = 'cancelled'`.
- Executors receive `is_cancelled: CancelCheck` and check it at stage boundaries; when cancelled, `_run_job` preserves `status = 'cancelled'` instead of overwriting it with `succeeded` or `failed`.

## Crash & Restart Recovery

- On initialization (`recover_on_init=True`), `JobManager.recover_interrupted_jobs()` scans SQLite for any jobs left in `status IN ('queued', 'running')` from a previous process crash or unexpected shutdown.
- Interrupted jobs are transitioned to `status = 'failed'` with error code `INTERRUPTED` and message `"Job interrupted by process restart; safe to retry."`, allowing callers or operators to inspect and invoke `retry_job(job_id)`.

## Retry Semantics

- `retry_job(job_id, run_async=True)` resets `status = 'queued'`, `progress = 0.0`, `error = None`, `completed_at = None`, and increments `attempt_count` when execution begins.
- `attempt_count` records the total number of execution attempts across initial submission and subsequent retries.
