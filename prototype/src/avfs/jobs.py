"""Unified Production Job Model & SQLite-backed JobManager for AVFS."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

JOB_TYPES: tuple[str, ...] = (
    "blender_render",
    "ai_video_generation",
    "continuity_review",
    "media_processing",
    "film_assembly",
    "script_analysis",
    "bible_reference_generation",
)

JOB_STATES: tuple[str, ...] = (
    "queued",
    "running",
    "succeeded",
    "failed",
    "cancelled",
)

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "queued": {"running", "cancelled", "failed"},
    "running": {"succeeded", "failed", "cancelled"},
    "succeeded": set(),
    "failed": {"queued"},
    "cancelled": {"queued"},
}


class JobError(ValueError):
    """Raised on invalid job submissions, state transitions, or missing jobs."""


@dataclass
class JobAttempt:
    """Persistent execution attempt record for a production job."""

    attempt_id: str
    job_id: str
    attempt_number: int
    status: str
    worker_owner: str | None
    started_at: str
    completed_at: str | None = None
    result_json: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    executor_metadata: dict[str, Any] = field(default_factory=dict)
    completion_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Job:
    """Persistent production job record."""

    job_id: str
    project_id: str
    episode_id: str | None
    job_type: str
    status: str = "queued"
    progress: float = 0.0
    input_revision: int | None = None
    input_parameters: dict[str, Any] = field(default_factory=dict)
    output_assets: list[str] = field(default_factory=list)
    error: dict[str, Any] | None = None
    attempt_count: int = 0
    created_at: str = ""
    started_at: str | None = None
    completed_at: str | None = None
    idempotency_key: str | None = None
    result: dict[str, Any] | None = None
    completion_metadata: dict[str, Any] = field(default_factory=dict)
    executor_metadata: dict[str, Any] = field(default_factory=dict)
    worker_owner: str | None = None
    retry_safe: bool = True
    attempt_history: list[dict[str, Any]] = field(default_factory=list)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _duration_seconds(started_at: str | None, completed_at: str | None) -> float | None:
    if not started_at or not completed_at:
        return None
    try:
        t0 = datetime.fromisoformat(started_at)
        t1 = datetime.fromisoformat(completed_at)
        return max(0.0, round((t1 - t0).total_seconds(), 3))
    except ValueError:
        return None


def _serialize_json_safe(value: Any, label: str = "value") -> str:
    """Serialize to JSON while rejecting NaN/Inf and raw binary objects."""
    try:
        return json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise JobError(f"Non-serializable {label}: {exc}") from exc


ProgressCallback = Callable[[float], None]
CancelCheck = Callable[[], bool]
JobExecutor = Callable[[Job, ProgressCallback, CancelCheck], dict[str, Any]]


class JobManager:
    """Thread- and process-safe SQLite-backed job manager with worker abstraction."""

    def __init__(self, db_path: str | Path, *, recover_on_init: bool = True) -> None:
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.worker_id = f"worker-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        self._lock = threading.RLock()
        self._executors: dict[str, JobExecutor] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._init_db()
        if recover_on_init:
            self.recover_interrupted_jobs()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    episode_id TEXT,
                    job_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress REAL NOT NULL,
                    input_revision INTEGER,
                    input_parameters TEXT NOT NULL,
                    output_assets TEXT NOT NULL,
                    error TEXT,
                    attempt_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    completed_at TEXT,
                    idempotency_key TEXT UNIQUE,
                    result_json TEXT,
                    completion_metadata TEXT NOT NULL DEFAULT '{}',
                    executor_metadata TEXT NOT NULL DEFAULT '{}',
                    worker_owner TEXT,
                    retry_safe INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
            migrations = {
                "result_json": "TEXT",
                "completion_metadata": "TEXT NOT NULL DEFAULT '{}'",
                "executor_metadata": "TEXT NOT NULL DEFAULT '{}'",
                "worker_owner": "TEXT",
                "retry_safe": "INTEGER NOT NULL DEFAULT 1",
            }
            for col, ddl in migrations.items():
                if col not in existing_cols:
                    conn.execute(f"ALTER TABLE jobs ADD COLUMN {col} {ddl}")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS job_attempts (
                    attempt_id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    attempt_number INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    worker_owner TEXT,
                    started_at TEXT NOT NULL,
                    completed_at TEXT,
                    result_json TEXT,
                    error TEXT,
                    executor_metadata TEXT NOT NULL DEFAULT '{}',
                    completion_metadata TEXT NOT NULL DEFAULT '{}'
                )
                """
            )
            conn.commit()

    def _row_to_attempt(self, row: sqlite3.Row) -> JobAttempt:
        return JobAttempt(
            attempt_id=row["attempt_id"],
            job_id=row["job_id"],
            attempt_number=int(row["attempt_number"]),
            status=row["status"],
            worker_owner=row["worker_owner"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
            result_json=json.loads(row["result_json"]) if row["result_json"] else None,
            error=json.loads(row["error"]) if row["error"] else None,
            executor_metadata=json.loads(row["executor_metadata"]) if row["executor_metadata"] else {},
            completion_metadata=json.loads(row["completion_metadata"]) if row["completion_metadata"] else {},
        )

    def _row_to_job(self, row: sqlite3.Row, attempts: list[JobAttempt] | None = None) -> Job:
        keys = set(row.keys())
        return Job(
            job_id=row["job_id"],
            project_id=row["project_id"],
            episode_id=row["episode_id"],
            job_type=row["job_type"],
            status=row["status"],
            progress=float(row["progress"]),
            input_revision=row["input_revision"],
            input_parameters=json.loads(row["input_parameters"]),
            output_assets=json.loads(row["output_assets"]),
            error=json.loads(row["error"]) if row["error"] else None,
            attempt_count=int(row["attempt_count"]),
            created_at=row["created_at"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
            idempotency_key=row["idempotency_key"],
            result=json.loads(row["result_json"]) if ("result_json" in keys and row["result_json"]) else None,
            completion_metadata=(
                json.loads(row["completion_metadata"])
                if ("completion_metadata" in keys and row["completion_metadata"])
                else {}
            ),
            executor_metadata=(
                json.loads(row["executor_metadata"])
                if ("executor_metadata" in keys and row["executor_metadata"])
                else {}
            ),
            worker_owner=row["worker_owner"] if "worker_owner" in keys else None,
            retry_safe=bool(row["retry_safe"]) if "retry_safe" in keys else True,
            attempt_history=[asdict(a) for a in attempts] if attempts is not None else [],
        )

    def _validate_transition(self, current: str, target: str, job_id: str) -> None:
        if target not in ALLOWED_TRANSITIONS.get(current, set()):
            raise JobError(f"Invalid job state transition for '{job_id}': '{current}' -> '{target}'.")

    def register_executor(self, job_type: str, executor: JobExecutor) -> None:
        if job_type not in JOB_TYPES:
            raise JobError(f"Unknown job_type '{job_type}'.")
        self._executors[job_type] = executor

    def submit_job(
        self,
        *,
        project_id: str,
        job_type: str,
        episode_id: str | None = None,
        input_revision: int | None = None,
        input_parameters: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        retry_safe: bool | None = None,
        run_async: bool = True,
    ) -> Job:
        """Submit a new job (or return existing job when idempotency_key matches)."""
        if job_type not in JOB_TYPES:
            raise JobError(f"Unsupported job_type '{job_type}'. Expected one of {JOB_TYPES}.")
        if not project_id or not isinstance(project_id, str):
            raise JobError("project_id must be a non-empty string.")

        params_dict = dict(input_parameters or {})
        params_json = _serialize_json_safe(params_dict, "input_parameters")
        is_retry_safe = (job_type != "ai_video_generation") if retry_safe is None else bool(retry_safe)

        with self._lock, self._connect() as conn:
            if idempotency_key:
                existing = conn.execute(
                    "SELECT * FROM jobs WHERE idempotency_key = ?", (idempotency_key,)
                ).fetchone()
                if existing is not None:
                    return self.get_job(existing["job_id"])

            jid = f"job-{uuid.uuid4().hex[:12]}"
            now = _utc_now()
            conn.execute(
                """
                INSERT INTO jobs (
                    job_id, project_id, episode_id, job_type, status, progress,
                    input_revision, input_parameters, output_assets, error,
                    attempt_count, created_at, started_at, completed_at, idempotency_key,
                    result_json, completion_metadata, executor_metadata, worker_owner, retry_safe
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    jid,
                    project_id,
                    episode_id,
                    job_type,
                    "queued",
                    0.0,
                    input_revision,
                    params_json,
                    "[]",
                    None,
                    0,
                    now,
                    None,
                    None,
                    idempotency_key,
                    None,
                    "{}",
                    "{}",
                    None,
                    1 if is_retry_safe else 0,
                ),
            )
            conn.commit()

        if job_type in self._executors:
            self._dispatch(jid, run_async=run_async)
        return self.get_job(jid)

    def _dispatch(self, job_id: str, *, run_async: bool) -> None:
        ev = threading.Event()
        with self._lock:
            self._cancel_events[job_id] = ev

        def _worker() -> None:
            attempt_id = f"att-{uuid.uuid4().hex[:12]}"
            with self._lock, self._connect() as conn:
                row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
                if row is None or row["status"] != "queued" or ev.is_set():
                    return
                now = _utc_now()
                attempt = int(row["attempt_count"]) + 1
                cur = conn.execute(
                    """
                    UPDATE jobs
                    SET status='running', started_at=?, completed_at=NULL, error=NULL,
                        progress=?, attempt_count=?, worker_owner=?
                    WHERE job_id=? AND status='queued'
                    """,
                    (now, 0.05, attempt, self.worker_id, job_id),
                )
                if cur.rowcount != 1:
                    conn.rollback()
                    return
                conn.execute(
                    """
                    INSERT INTO job_attempts (
                        attempt_id, job_id, attempt_number, status, worker_owner, started_at
                    ) VALUES (?, ?, ?, 'running', ?, ?)
                    """,
                    (attempt_id, job_id, attempt, self.worker_id, now),
                )
                conn.commit()
            job = self.get_job(job_id)

            executor = self._executors[job.job_type]
            try:
                res = executor(
                    job,
                    lambda p: self.update_progress(job_id, p),
                    ev.is_set,
                )
                if ev.is_set() or self.get_job(job_id).status == "cancelled":
                    self._finalize_cancelled_attempt(job_id, attempt_id)
                    return
                if not isinstance(res, dict):
                    raise JobError(f"Executor for '{job.job_type}' must return a dict, got {type(res).__name__}.")
                _serialize_json_safe(res, "executor result")
                outputs = list(res.get("output_assets", []))
                exec_meta = dict(res.get("executor_metadata", {}))
                for k in ("provider", "model", "duration", "estimated_cost", "actual_cost", "provider_task_id"):
                    if k in res and k not in exec_meta and res[k] is not None:
                        exec_meta[k] = res[k]
                if "cost_metadata" in res and isinstance(res["cost_metadata"], dict):
                    if "estimated_usd" in res["cost_metadata"] and "estimated_cost" not in exec_meta:
                        exec_meta["estimated_cost"] = res["cost_metadata"]["estimated_usd"]
                    if "actual_usd" in res["cost_metadata"] and "actual_cost" not in exec_meta:
                        exec_meta["actual_cost"] = res["cost_metadata"]["actual_usd"]
                self.complete_job(
                    job_id,
                    output_assets=outputs,
                    result=res,
                    executor_metadata=exec_meta,
                    attempt_id=attempt_id,
                )
            except Exception as exc:
                if ev.is_set() or self.get_job(job_id).status == "cancelled":
                    self._finalize_cancelled_attempt(job_id, attempt_id)
                else:
                    code = "NON_SERIALIZABLE_RESULT" if "Non-serializable" in str(exc) else type(exc).__name__
                    self.fail_job(job_id, code=code, message=str(exc), attempt_id=attempt_id)

        if run_async:
            t = threading.Thread(target=_worker, daemon=True)
            with self._lock:
                self._threads[job_id] = t
            t.start()
        else:
            _worker()

    def _finalize_cancelled_attempt(self, job_id: str, attempt_id: str) -> None:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT status FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row and row["status"] in ("queued", "running"):
                conn.execute(
                    "UPDATE jobs SET status='cancelled', completed_at=?, worker_owner=NULL WHERE job_id=?",
                    (now, job_id),
                )
            conn.execute(
                "UPDATE job_attempts SET status='cancelled', completed_at=? WHERE attempt_id=? AND status='running'",
                (now, attempt_id),
            )
            conn.commit()

    def get_job_history(self, job_id: str) -> list[JobAttempt]:
        """Return ordered execution attempt history for a job."""
        with self._lock, self._connect() as conn:
            exists = conn.execute("SELECT 1 FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if exists is None:
                raise JobError(f"Job '{job_id}' not found.")
            rows = conn.execute(
                "SELECT * FROM job_attempts WHERE job_id = ? ORDER BY attempt_number ASC",
                (job_id,),
            ).fetchall()
            return [self._row_to_attempt(r) for r in rows]

    def get_job_result(self, job_id: str) -> dict[str, Any] | None:
        """Return the persisted JSON result dictionary for a job directly from SQLite."""
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT result_json FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                raise JobError(f"Job '{job_id}' not found.")
            return json.loads(row["result_json"]) if row["result_json"] else None

    def get_job(self, job_id: str) -> Job:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                raise JobError(f"Job '{job_id}' not found.")
            att_rows = conn.execute(
                "SELECT * FROM job_attempts WHERE job_id = ? ORDER BY attempt_number ASC",
                (job_id,),
            ).fetchall()
            attempts = [self._row_to_attempt(r) for r in att_rows]
            return self._row_to_job(row, attempts=attempts)

    def list_jobs(
        self,
        *,
        project_id: str | None = None,
        status: str | None = None,
        job_type: str | None = None,
    ) -> list[Job]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if job_type is not None:
            clauses.append("job_type = ?")
            params.append(job_type)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock, self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM jobs {where} ORDER BY created_at DESC, rowid DESC", params).fetchall()
            return [self._row_to_job(r) for r in rows]

    def update_progress(self, job_id: str, progress: float) -> Job:
        clamped = max(0.0, min(1.0, float(progress)))
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE jobs SET progress = ? WHERE job_id = ? AND status = 'running'", (clamped, job_id))
            conn.commit()
        return self.get_job(job_id)

    def complete_job(
        self,
        job_id: str,
        *,
        output_assets: list[str] | None = None,
        result: dict[str, Any] | None = None,
        executor_metadata: dict[str, Any] | None = None,
        completion_metadata: dict[str, Any] | None = None,
        attempt_id: str | None = None,
    ) -> Job:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT status, started_at FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                raise JobError(f"Job '{job_id}' not found.")
            self._validate_transition(row["status"], "succeeded", job_id)

            res_json = _serialize_json_safe(result, "result") if result is not None else None
            exec_meta = dict(executor_metadata or {})
            comp_meta = dict(completion_metadata or {})
            dur = _duration_seconds(row["started_at"], now)
            if dur is not None:
                comp_meta.setdefault("duration_sec", dur)
            comp_meta.setdefault("output_count", len(output_assets or []))
            comp_meta.setdefault("worker_id", self.worker_id)

            exec_json = _serialize_json_safe(exec_meta, "executor_metadata")
            comp_json = _serialize_json_safe(comp_meta, "completion_metadata")
            assets_json = _serialize_json_safe(list(output_assets or []), "output_assets")

            conn.execute(
                """
                UPDATE jobs
                SET status='succeeded', progress=1.0, output_assets=?, result_json=?,
                    executor_metadata=?, completion_metadata=?, completed_at=?, error=NULL, worker_owner=NULL
                WHERE job_id=?
                """,
                (assets_json, res_json, exec_json, comp_json, now, job_id),
            )
            if attempt_id:
                conn.execute(
                    """
                    UPDATE job_attempts
                    SET status='succeeded', completed_at=?, result_json=?, error=NULL,
                        executor_metadata=?, completion_metadata=?
                    WHERE attempt_id=?
                    """,
                    (now, res_json, exec_json, comp_json, attempt_id),
                )
            conn.commit()
        return self.get_job(job_id)

    def fail_job(
        self,
        job_id: str,
        *,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        attempt_id: str | None = None,
    ) -> Job:
        now = _utc_now()
        err = {"code": code, "message": message, "details": details or {}}
        err_json = _serialize_json_safe(err, "error")
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT status, started_at FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                raise JobError(f"Job '{job_id}' not found.")
            self._validate_transition(row["status"], "failed", job_id)
            comp_meta = {"duration_sec": _duration_seconds(row["started_at"], now), "worker_id": self.worker_id}
            comp_json = _serialize_json_safe(comp_meta, "completion_metadata")
            conn.execute(
                """
                UPDATE jobs
                SET status='failed', error=?, completed_at=?, completion_metadata=?, worker_owner=NULL
                WHERE job_id=?
                """,
                (err_json, now, comp_json, job_id),
            )
            if attempt_id:
                conn.execute(
                    """
                    UPDATE job_attempts
                    SET status='failed', completed_at=?, error=?, completion_metadata=?
                    WHERE attempt_id=?
                    """,
                    (now, err_json, comp_json, attempt_id),
                )
            conn.commit()
        return self.get_job(job_id)

    def cancel_job(self, job_id: str) -> Job:
        with self._lock:
            job = self.get_job(job_id)
            self._validate_transition(job.status, "cancelled", job_id)
            if job_id in self._cancel_events:
                self._cancel_events[job_id].set()
            now = _utc_now()
            with self._connect() as conn:
                conn.execute(
                    "UPDATE jobs SET status='cancelled', completed_at=?, worker_owner=NULL WHERE job_id=?",
                    (now, job_id),
                )
                conn.execute(
                    "UPDATE job_attempts SET status='cancelled', completed_at=? WHERE job_id=? AND status='running'",
                    (now, job_id),
                )
                conn.commit()
            return self.get_job(job_id)

    def retry_job(
        self,
        job_id: str,
        *,
        run_async: bool = True,
        force_reconcile: bool = False,
    ) -> Job:
        with self._lock:
            job = self.get_job(job_id)
            self._validate_transition(job.status, "queued", job_id)
            if not job.retry_safe and job.error and job.error.get("code") == "RECONCILIATION_REQUIRED" and not force_reconcile:
                raise JobError(
                    f"Job '{job_id}' involves an external provider and requires reconciliation before retrying "
                    "(pass force_reconcile=True after verifying provider status)."
                )
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE jobs
                    SET status='queued', progress=0.0, error=NULL, completed_at=NULL, worker_owner=NULL
                    WHERE job_id=?
                    """,
                    (job_id,),
                )
                conn.commit()
        if job.job_type in self._executors:
            self._dispatch(job_id, run_async=run_async)
        return self.get_job(job_id)

    def recover_interrupted_jobs(self) -> list[str]:
        """Detect stale running jobs from a previous crash; leave queued jobs recoverable."""
        now = _utc_now()
        recovered: list[str] = []
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT job_id, worker_owner, retry_safe, started_at FROM jobs WHERE status = 'running'"
            ).fetchall()
            for r in rows:
                jid = r["job_id"]
                stale_owner = r["worker_owner"]
                if stale_owner == self.worker_id:
                    continue
                is_safe = bool(r["retry_safe"])
                if is_safe:
                    err = {
                        "code": "INTERRUPTED_BY_RESTART",
                        "message": f"Job was interrupted by process restart (stale worker_owner={stale_owner}).",
                        "details": {"stale_worker_owner": stale_owner},
                    }
                else:
                    err = {
                        "code": "RECONCILIATION_REQUIRED",
                        "message": (
                            "External provider job was interrupted mid-execution; reconcile provider task "
                            "before retrying to avoid duplicate cost."
                        ),
                        "details": {"stale_worker_owner": stale_owner},
                    }
                err_json = _serialize_json_safe(err, "error")
                comp_json = _serialize_json_safe(
                    {"duration_sec": _duration_seconds(r["started_at"], now), "recovered_by": self.worker_id},
                    "completion_metadata",
                )
                conn.execute(
                    """
                    UPDATE jobs
                    SET status='failed', error=?, completed_at=?, completion_metadata=?, worker_owner=NULL
                    WHERE job_id=? AND status='running'
                    """,
                    (err_json, now, comp_json, jid),
                )
                conn.execute(
                    """
                    UPDATE job_attempts
                    SET status='failed', completed_at=?, error=?, completion_metadata=?
                    WHERE job_id=? AND status='running'
                    """,
                    (now, err_json, comp_json, jid),
                )
                recovered.append(jid)
            conn.commit()
        return recovered

    def resume_queued_jobs(self, *, run_async: bool = True) -> list[str]:
        """Dispatch any persisted 'queued' jobs that have a registered executor."""
        resumed: list[str] = []
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT job_id, job_type FROM jobs WHERE status = 'queued' ORDER BY created_at ASC, rowid ASC"
            ).fetchall()
        for r in rows:
            jid = r["job_id"]
            if r["job_type"] in self._executors:
                t = self._threads.get(jid)
                if t is None or not t.is_alive():
                    self._dispatch(jid, run_async=run_async)
                    resumed.append(jid)
        return resumed

    def wait_for_job(self, job_id: str, timeout: float = 30.0) -> Job:
        """Wait for an async job thread to finish (helper for tests & sync callers)."""
        t = self._threads.get(job_id)
        if t is not None and t.is_alive():
            t.join(timeout=timeout)
        return self.get_job(job_id)
