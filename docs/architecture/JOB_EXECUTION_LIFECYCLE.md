# Job Execution Lifecycle, Recovery, and Cost Tracking

## Enforced State Machine

`avfs.jobs.ALLOWED_TRANSITIONS` enforces:

```text
queued ──▶ running ──▶ succeeded
  │          │
  │          ├──▶ failed ──(retry_job)──▶ queued
  │          │
  └──▶ cancelled ◀──┘
         │
         └──(retry_job)──▶ queued
```

Invalid transitions (such as completing or cancelling a `succeeded` job, or retrying a `succeeded` job) raise `JobError`.

## Attempt History (`job_attempts`)

Every execution attempt inserts a `JobAttempt` row (`attempt_id`, `job_id`, `attempt_number`, `status`, `worker_owner`, `started_at`, `completed_at`, `result_json`, `error`, `executor_metadata`, `completion_metadata`).

Retrying a failed or cancelled job resets the top-level `jobs` row to `queued` while preserving all previous attempt rows in `job_attempts`.

## Crash Recovery & Duplicate Worker Prevention

- **Atomic claim**: `_dispatch` claims a job with `UPDATE jobs SET status='running', worker_owner=?, ... WHERE job_id=? AND status='queued'` and checks `rowcount == 1`, preventing duplicate workers.
- **Queued jobs**: Remain `queued` and recoverable across restarts.
- **Interrupted `running` jobs**: Detected via `worker_owner != self.worker_id` during `recover_interrupted_jobs()`:
  - `retry_safe=True` jobs transition to `failed` with `INTERRUPTED_BY_RESTART`.
  - `retry_safe=False` external provider jobs (such as `ai_video_generation`) transition to `failed` with `RECONCILIATION_REQUIRED`.
- **Reconciliation guard**: `retry_job(job_id)` refuses to blindly resubmit a `RECONCILIATION_REQUIRED` job unless `force_reconcile=True` is explicitly passed after verifying provider state.

## Execution & Cost Metadata

Executors record extensible `executor_metadata` (`provider`, `model`, `duration`, `provider_task_id`, `estimated_cost`, `actual_cost`) and `completion_metadata` (`duration_sec`, `output_count`, `worker_id`). Cost fields remain `None` unless supplied by a provider or caller—cost values are never fabricated.
