"""MVP-11.7 Job System Reliability & Unification tests."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from avfs import mcp_server, project
from avfs.jobs import JobError, JobManager
from avfs.job_workers import register_default_executors
from avfs.server import StudioBackend, create_server


def _film_doc(film_id: str = "u_film", duration: float = 0.25) -> dict:
    return {
        "format": "avfs-film",
        "version": 1,
        "id": film_id,
        "title": "Unification Test Film",
        "fps": 24,
        "actors": [
            {
                "id": "hero",
                "name": "Hero",
                "appearance": {
                    "skin_tone": "#f0c8a8",
                    "hair_color": "#2b1d14",
                    "shirt_color": "#2f6fed",
                    "pants_color": "#2c3440",
                    "height": 1.72,
                },
            }
        ],
        "scenes": [
            {
                "id": "sc1",
                "name": "Studio",
                "duration": duration,
                "environment": {"type": "studio_room"},
                "actors": [
                    {
                        "id": "hero",
                        "name": "Hero",
                        "keyframes": [
                            {
                                "time": 0.0,
                                "action": "idle",
                                "transform": {"position": [0.0, 0.0, 0.0], "rotation": [0.0, 0.0, 0.0]},
                            }
                        ],
                    }
                ],
                "shots": [
                    {
                        "id": "sh1",
                        "start": 0.0,
                        "end": duration,
                        "production_mode": "deterministic",
                        "camera": {
                            "position": [0.0, -3.5, 1.4],
                            "target": [0.0, 0.0, 1.0],
                            "lens_mm": 35.0,
                        },
                    }
                ],
            }
        ],
    }


def test_1_persistent_rich_result_after_restart(tmp_path):
    db = tmp_path / "jobs.db"
    mgr1 = JobManager(db)
    mgr1.register_executor(
        "continuity_review",
        lambda job, rp, ic: {
            "output_assets": ["asset_1"],
            "continuity_warnings": [{"field": "lighting", "severity": "warning"}],
            "executor_metadata": {"provider": "avfs", "duration": 1.5},
        },
    )
    job = mgr1.submit_job(project_id="p1", job_type="continuity_review", input_revision=2, run_async=False)
    assert job.status == "succeeded"

    # Fresh JobManager simulating process restart
    mgr2 = JobManager(db)
    persisted_res = mgr2.get_job_result(job.job_id)
    assert persisted_res is not None
    assert persisted_res["continuity_warnings"][0]["field"] == "lighting"
    loaded = mgr2.get_job(job.job_id)
    assert loaded.result == persisted_res
    assert loaded.executor_metadata["provider"] == "avfs"
    assert loaded.completion_metadata["output_count"] == 1
    assert len(loaded.attempt_history) == 1
    assert loaded.attempt_history[0]["status"] == "succeeded"


def test_2_non_serializable_result_fails_explicitly(tmp_path):
    db = tmp_path / "jobs.db"
    mgr = JobManager(db)
    mgr.register_executor("media_processing", lambda job, rp, ic: {"bad": b"raw-binary-bytes"})
    job = mgr.submit_job(project_id="p2", job_type="media_processing", run_async=False)
    assert job.status == "failed"
    assert job.error is not None
    assert job.error["code"] == "NON_SERIALIZABLE_RESULT"
    history = mgr.get_job_history(job.job_id)
    assert len(history) == 1
    assert history[0].status == "failed"
    assert history[0].error["code"] == "NON_SERIALIZABLE_RESULT"


def test_3_4_5_web_studio_unification_polling_and_cancel(tmp_path):
    root = tmp_path / "projects"
    mcp_server.configure(root)
    mcp_server.create_project("uni_proj", "Unified Web Project")
    mcp_server.update_film("uni_proj", _film_doc("uni_proj", duration=0.25))

    # Confirm StudioBackend has no separate self.jobs store
    backend = StudioBackend(root)
    assert not hasattr(backend, "jobs")
    assert not hasattr(backend, "start_job")

    srv = create_server(root, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        # Legacy /preview route creates authoritative JobManager job
        req_prev = urllib.request.Request(
            f"{base}/api/projects/uni_proj/preview",
            data=json.dumps({"backend": "software", "run_async": False}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_prev, timeout=5) as resp:
            assert resp.status == 202
            prev_job = json.loads(resp.read().decode("utf-8"))
        assert prev_job["job_id"] == prev_job["id"]
        assert prev_job["job_type"] == "blender_render"
        assert prev_job["kind"] == "blender_render"
        assert prev_job["status"] == "succeeded"

        # Legacy /generate route creates authoritative ai_video_generation job
        req_gen = urllib.request.Request(
            f"{base}/api/projects/uni_proj/generate",
            data=json.dumps({"prompt": "Close up reaction", "duration": 2.0, "run_async": False}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_gen, timeout=5) as resp:
            assert resp.status == 202
            gen_job = json.loads(resp.read().decode("utf-8"))
        assert gen_job["job_type"] == "ai_video_generation"
        assert gen_job["status"] == "succeeded"
        assert gen_job["executor_metadata"]["provider"] == "mock-video-provider"
        assert gen_job["executor_metadata"]["estimated_cost"] is None

        # Unified polling & history endpoints
        with urllib.request.urlopen(f"{base}/api/jobs/{prev_job['job_id']}/history", timeout=5) as resp:
            hist = json.loads(resp.read().decode("utf-8"))
        assert len(hist["attempts"]) == 1
        assert hist["attempts"][0]["status"] == "succeeded"

        # Unified cancellation on a queued job (no executor registered for film_assembly in a fresh JobManager)
        with urllib.request.urlopen(f"{base}/api/jobs?project_id=uni_proj", timeout=5) as resp:
            all_jobs = json.loads(resp.read().decode("utf-8"))
        assert all_jobs["count"] >= 2

        # studio.js uses unified status handling
        studio_js = (Path(__file__).resolve().parents[1] / "web" / "studio.js").read_text(encoding="utf-8")
        assert '"succeeded"' in studio_js
        assert "job.job_id || job.id" in studio_js
    finally:
        srv.shutdown()
        srv.server_close()


def test_5_unified_cancel_queued_job_via_http(tmp_path):
    root = tmp_path / "projects"
    srv = create_server(root, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        # Submit a queued job directly via SQLite/POST without executor? Wait: default executors are registered.
        # Use a blocking executor or cancel via JobManager directly; here test /api/jobs/<jid>/cancel on queued job:
        mgr = JobManager(root / ".avfs_jobs.db")
        queued = mgr.submit_job(project_id="p_cancel", job_type="media_processing", run_async=True)
        assert queued.status == "queued"

        req = urllib.request.Request(f"{base}/api/jobs/{queued.job_id}/cancel", data=b"{}", method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            cancelled = json.loads(resp.read().decode("utf-8"))
        assert cancelled["status"] == "cancelled"
    finally:
        srv.shutdown()
        srv.server_close()


def test_6_retry_preserves_attempt_history(tmp_path):
    mgr = JobManager(tmp_path / "jobs.db")
    calls = {"n": 0}

    def _flaky(job, rp, ic):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom attempt 1")
        return {"output_assets": ["out_v2"], "ok": True}

    mgr.register_executor("blender_render", _flaky)
    j1 = mgr.submit_job(project_id="p_hist", job_type="blender_render", run_async=False)
    assert j1.status == "failed"

    j2 = mgr.retry_job(j1.job_id, run_async=False)
    assert j2.status == "succeeded"
    assert j2.attempt_count == 2

    attempts = mgr.get_job_history(j1.job_id)
    assert len(attempts) == 2
    assert attempts[0].attempt_number == 1
    assert attempts[0].status == "failed"
    assert "boom attempt 1" in attempts[0].error["message"]
    assert attempts[1].attempt_number == 2
    assert attempts[1].status == "succeeded"
    assert attempts[1].result_json == {"output_assets": ["out_v2"], "ok": True}
    assert attempts[0].attempt_id != attempts[1].attempt_id


def test_7_invalid_state_transitions(tmp_path):
    mgr = JobManager(tmp_path / "jobs.db")
    mgr.register_executor("continuity_review", lambda j, rp, ic: {"output_assets": []})
    done = mgr.submit_job(project_id="p_state", job_type="continuity_review", run_async=False)
    assert done.status == "succeeded"

    with pytest.raises(JobError, match="Invalid job state transition"):
        mgr.complete_job(done.job_id)
    with pytest.raises(JobError, match="Invalid job state transition"):
        mgr.fail_job(done.job_id, code="X", message="no")
    with pytest.raises(JobError, match="Invalid job state transition"):
        mgr.cancel_job(done.job_id)
    with pytest.raises(JobError, match="Invalid job state transition"):
        mgr.retry_job(done.job_id)


def test_8_9_idempotency_and_concurrency_with_readers(tmp_path):
    db = tmp_path / "jobs.db"
    mgr = JobManager(db)
    mgr.register_executor(
        "media_processing",
        lambda j, rp, ic: {"output_assets": [f"a_{j.input_parameters['k']}"]},
    )
    # Duplicate idempotency_key
    a = mgr.submit_job(project_id="pc", job_type="media_processing", input_parameters={"k": 1}, idempotency_key="idem-1", run_async=False)
    b = mgr.submit_job(project_id="pc", job_type="media_processing", input_parameters={"k": 1}, idempotency_key="idem-1", run_async=False)
    assert a.job_id == b.job_id

    # Simultaneous submissions + concurrent readers
    created_ids: list[str] = []
    lock = threading.Lock()
    errors: list[Exception] = []

    def _writer(i: int):
        try:
            j = mgr.submit_job(project_id="pc", job_type="media_processing", input_parameters={"k": i}, run_async=True)
            with lock:
                created_ids.append(j.job_id)
        except Exception as exc:
            with lock:
                errors.append(exc)

    def _reader():
        try:
            for _ in range(10):
                mgr.list_jobs(project_id="pc")
                time.sleep(0.005)
        except Exception as exc:
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=_writer, args=(i,)) for i in range(10)]
    threads += [threading.Thread(target=_reader) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert len(created_ids) == 10
    for jid in created_ids:
        assert mgr.wait_for_job(jid, timeout=5.0).status == "succeeded"


def test_10_11_restart_recovery_and_external_provider_reconciliation(tmp_path):
    db = tmp_path / "jobs.db"
    mgr1 = JobManager(db)
    q_job = mgr1.submit_job(project_id="p_rec", job_type="blender_render", run_async=False)
    run_safe = mgr1.submit_job(project_id="p_rec", job_type="media_processing", run_async=False)
    run_ext = mgr1.submit_job(project_id="p_rec", job_type="ai_video_generation", input_parameters={"prompt": "x"}, run_async=False)

    # Simulate crash: q_job remains queued; run_safe & run_ext left running with stale worker_owner
    with sqlite3.connect(db) as conn:
        conn.execute(
            "UPDATE jobs SET status='running', worker_owner='dead-worker-999', started_at='2026-01-01T00:00:00+00:00' WHERE job_id IN (?, ?)",
            (run_safe.job_id, run_ext.job_id),
        )
        conn.commit()

    mgr2 = JobManager(db, recover_on_init=True)
    # Queued job remains recoverable
    assert mgr2.get_job(q_job.job_id).status == "queued"
    # Safe running job marked INTERRUPTED_BY_RESTART
    rec_safe = mgr2.get_job(run_safe.job_id)
    assert rec_safe.status == "failed"
    assert rec_safe.error["code"] == "INTERRUPTED_BY_RESTART"
    # External provider job marked RECONCILIATION_REQUIRED and blocks blind retry
    rec_ext = mgr2.get_job(run_ext.job_id)
    assert rec_ext.status == "failed"
    assert rec_ext.error["code"] == "RECONCILIATION_REQUIRED"
    assert rec_ext.retry_safe is False

    with pytest.raises(JobError, match="reconciliation"):
        mgr2.retry_job(run_ext.job_id, run_async=False)

    # Explicit force_reconcile=True allows retry after operator reconciliation
    mgr2.register_executor("ai_video_generation", lambda j, rp, ic: {"output_assets": ["reconciled_clip"]})
    retried = mgr2.retry_job(run_ext.job_id, run_async=False, force_reconcile=True)
    assert retried.status == "succeeded"
    assert retried.output_assets == ["reconciled_clip"]


def test_12_13_blender_and_mock_ai_video_compatibility(tmp_path):
    root = tmp_path / "projects"
    project.create_project(root, "compat_proj", title="Compat")
    project.save_film(root, "compat_proj", _film_doc("compat_proj", duration=0.25))

    mgr = JobManager(root / ".avfs_jobs.db")
    register_default_executors(mgr, root)

    b_job = mgr.submit_job(
        project_id="compat_proj",
        job_type="blender_render",
        input_parameters={"backend": "software", "width": 160, "height": 90, "fps": 12.0},
        run_async=False,
    )
    assert b_job.status == "succeeded"
    assert b_job.executor_metadata["provider"] == "software"
    assert b_job.executor_metadata["estimated_cost"] is None

    ai_job = mgr.submit_job(
        project_id="compat_proj",
        job_type="ai_video_generation",
        input_parameters={"prompt": "Walk cycle", "duration": 2.5},
        run_async=False,
    )
    assert ai_job.status == "succeeded"
    assert ai_job.retry_safe is False
    assert ai_job.executor_metadata["provider"] == "mock-video-provider"
    assert ai_job.executor_metadata["duration"] == 2.5
    assert ai_job.executor_metadata["actual_cost"] is None
