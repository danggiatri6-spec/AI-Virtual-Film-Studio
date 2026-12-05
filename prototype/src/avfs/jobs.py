"""Unified Production Job Model & SQLite-backed JobManager for AVFS."""
from __future__ import annotations

import json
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
)

JOB_STATES: tuple[str, ...] = (
    "queued",
    "running",
    "succeeded",
    "failed",
    "cancelled",
)


class JobError(ValueError):
    """Raised on invalid job submissions, state transitions, or missing jobs."""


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


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


ProgressCallback = Callable[[float], None]
CancelCheck = Callable[[], bool]
JobExecutor = Callable[[Job, ProgressCallback, CancelCheck], dict[str, Any]]


class JobManager:
    """Thread- and process-safe SQLite-backed job manager with worker abstraction."""

    def __init__(self, db_path: str | Path, *, recover_on_init: bool = True) -> None:
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._executors: dict[str, JobExecutor] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._results: dict[str, dict[str, Any]] = {}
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
                    idempotency_key TEXT UNIQUE
                )
                """
            )
            conn.commit()

    def _row_to_job(self, row: sqlite3.Row) -> Job:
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
        )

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
        run_async: bool = True,
    ) -> Job:
        """Submit a new job (or return existing job when idempotency_key matches)."""
        if job_type not in JOB_TYPES:
            raise JobError(f"Unsupported job_type '{job_type}'. Expected one of {JOB_TYPES}.")
        if not project_id or not isinstance(project_id, str):
            raise JobError("project_id must be a non-empty string.")

        with self._lock, self._connect() as conn:
            if idempotency_key:
                existing = conn.execute(
                    "SELECT * FROM jobs WHERE idempotency_key = ?", (idempotency_key,)
                ).fetchone()
                if existing is not None:
                    return self._row_to_job(existing)

            jid = f"job-{uuid.uuid4().hex[:12]}"
            now = _utc_now()
            job = Job(
                job_id=jid,
                project_id=project_id,
                episode_id=episode_id,
                job_type=job_type,
                status="queued",
                progress=0.0,
                input_revision=input_revision,
                input_parameters=dict(input_parameters or {}),
                output_assets=[],
                error=None,
                attempt_count=0,
                created_at=now,
                idempotency_key=idempotency_key,
            )
            conn.execute(
                """
                INSERT INTO jobs (
                    job_id, project_id, episode_id, job_type, status, progress,
                    input_revision, input_parameters, output_assets, error,
                    attempt_count, created_at, started_at, completed_at, idempotency_key
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.job_id,
                    job.project_id,
                    job.episode_id,
                    job.job_type,
                    job.status,
                    job.progress,
                    job.input_revision,
                    json.dumps(job.input_parameters),
                    json.dumps(job.output_assets),
                    None,
                    job.attempt_count,
                    job.created_at,
                    None,
                    None,
                    job.idempotency_key,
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
            with self._lock:
                job = self.get_job(job_id)
                if job.status == "cancelled" or ev.is_set():
                    return
                now = _utc_now()
                attempt = job.attempt_count + 1
                with self._connect() as conn:
                    conn.execute(
                        "UPDATE jobs SET status=?, started_at=?, completed_at=NULL, error=NULL, progress=?, attempt_count=? WHERE job_id=?",
                        ("running", now, 0.05, attempt, job_id),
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
                if ev.is_set():
                    self.cancel_job(job_id)
                    return
                outputs = list(res.get("output_assets", [])) if isinstance(res, dict) else []
                if isinstance(res, dict):
                    with self._lock:
                        self._results[job_id] = dict(res)
                self.complete_job(job_id, output_assets=outputs)
            except Exception as exc:
                if ev.is_set():
                    self.cancel_job(job_id)
                else:
                    self.fail_job(job_id, code=type(exc).__name__, message=str(exc))

        if run_async:
            t = threading.Thread(target=_worker, daemon=True)
            with self._lock:
                self._threads[job_id] = t
            t.start()
        else:
            _worker()

    def get_job_result(self, job_id: str) -> dict[str, Any] | None:
        """Return the raw in-memory executor result dictionary for a completed job, if available."""
        with self._lock:
            res = self._results.get(job_id)
            return dict(res) if res is not None else None

    def get_job(self, job_id: str) -> Job:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                raise JobError(f"Job '{job_id}' not found.")
            return self._row_to_job(row)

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

    def complete_job(self, job_id: str, *, output_assets: list[str] | None = None) -> Job:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET status='succeeded', progress=1.0, output_assets=?, completed_at=?, error=NULL WHERE job_id=?",
                (json.dumps(list(output_assets or [])), now, job_id),
            )
            conn.commit()
        return self.get_job(job_id)

    def fail_job(self, job_id: str, *, code: str, message: str, details: dict[str, Any] | None = None) -> Job:
        now = _utc_now()
        err = {"code": code, "message": message, "details": details or {}}
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET status='failed', error=?, completed_at=? WHERE job_id=?",
                (json.dumps(err), now, job_id),
            )
            conn.commit()
        return self.get_job(job_id)

    def cancel_job(self, job_id: str) -> Job:
        with self._lock:
            job = self.get_job(job_id)
            if job.status in ("succeeded", "failed"):
                raise JobError(f"Cannot cancel job '{job_id}' in terminal state '{job.status}'.")
            if job_id in self._cancel_events:
                self._cancel_events[job_id].set()
            now = _utc_now()
            with self._connect() as conn:
                conn.execute(
                    "UPDATE jobs SET status='cancelled', completed_at=? WHERE job_id=?",
                    (now, job_id),
                )
                conn.commit()
            return self.get_job(job_id)

    def retry_job(self, job_id: str, *, run_async: bool = True) -> Job:
        with self._lock:
            job = self.get_job(job_id)
            if job.status not in ("failed", "cancelled"):
                raise JobError(f"Only failed or cancelled jobs can be retried (status={job.status}).")
            with self._connect() as conn:
                conn.execute(
                    "UPDATE jobs SET status='queued', progress=0.0, error=NULL, completed_at=NULL WHERE job_id=?",
                    (job_id,),
                )
                conn.commit()
        if job.job_type in self._executors:
            self._dispatch(job_id, run_async=run_async)
        return self.get_job(job_id)

    def recover_interrupted_jobs(self) -> list[str]:
        """Mark any jobs left in 'running' or 'queued' from a previous process crash as interrupted/failed."""
        now = _utc_now()
        recovered: list[str] = []
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT job_id FROM jobs WHERE status = 'running'").fetchall()
            for r in rows:
                jid = r["job_id"]
                err = {"code": "INTERRUPTED_BY_RESTART", "message": "Job was interrupted by process restart."}
                conn.execute(
                    "UPDATE jobs SET status='failed', error=?, completed_at=? WHERE job_id=?",
                    (json.dumps(err), now, jid),
                )
                recovered.append(jid)
            conn.commit()
        return recovered

    def wait_for_job(self, job_id: str, timeout: float = 30.0) -> Job:
        """Wait for an async job thread to finish (helper for tests & sync callers)."""
        t = self._threads.get(job_id)
        if t is not None and t.is_alive():
            t.join(timeout=timeout)
        return self.get_job(job_id)
