"""MVP-11.6 Unified Production Job System tests."""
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
from avfs.asset_validation import validate_film_asset_references
from avfs.assets import UnifiedAssetRegistry
from avfs.film import FilmFormatError, validate_film
from avfs.job_workers import register_default_executors
from avfs.jobs import JobError, JobManager
from avfs.render.blender import find_blender
from avfs.server import create_server


def _minimal_film(film_id: str = "job_test_film", duration: float = 0.25) -> dict:
    return {
        "format": "avfs-film",
        "version": 1,
        "id": film_id,
        "title": "Job Test Film",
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
                            {"time": 0.0, "action": "idle", "transform": {"position": [0.0, 0.0, 0.0], "rotation": [0.0, 0.0, 0.0]}}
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


def test_job_submission_persistence_and_status_transitions(tmp_path):
    db = tmp_path / "jobs.db"
    mgr = JobManager(db)
    seen_inputs: list[int] = []

    def _exec(job, report_progress, is_cancelled):
        seen_inputs.append(job.input_parameters.get("x"))
        report_progress(0.5)
        return {"output_assets": ["asset_out_1"]}

    mgr.register_executor("media_processing", _exec)
    job = mgr.submit_job(
        project_id="proj_a",
        job_type="media_processing",
        episode_id="ep01",
        input_revision=3,
        input_parameters={"x": 42},
        run_async=False,
    )
    assert job.status == "succeeded"
    assert job.progress == 1.0
    assert job.output_assets == ["asset_out_1"]
    assert job.episode_id == "ep01"
    assert job.input_revision == 3
    assert job.attempt_count == 1
    assert seen_inputs == [42]

    # Persistent across fresh JobManager instance
    mgr2 = JobManager(db)
    loaded = mgr2.get_job(job.job_id)
    assert loaded.job_id == job.job_id
    assert loaded.status == "succeeded"
    assert loaded.output_assets == ["asset_out_1"]
    assert loaded.created_at and loaded.started_at and loaded.completed_at


def test_job_progress_updates(tmp_path):
    mgr = JobManager(tmp_path / "jobs.db")
    gate = threading.Event()

    def _exec(job, report_progress, is_cancelled):
        report_progress(0.25)
        gate.wait(timeout=5.0)
        report_progress(0.75)
        return {"output_assets": []}

    mgr.register_executor("continuity_review", _exec)
    job = mgr.submit_job(project_id="proj_p", job_type="continuity_review", run_async=True)
    deadline = time.time() + 3.0
    while time.time() < deadline:
        cur = mgr.get_job(job.job_id)
        if cur.status == "running" and cur.progress >= 0.25:
            break
        time.sleep(0.02)
    cur = mgr.get_job(job.job_id)
    assert cur.status == "running"
    assert cur.progress == pytest.approx(0.25)

    gate.set()
    done = mgr.wait_for_job(job.job_id, timeout=5.0)
    assert done.status == "succeeded"
    assert done.progress == 1.0


def test_job_failure_and_retry(tmp_path):
    mgr = JobManager(tmp_path / "jobs.db")
    attempts = {"count": 0}

    def _flaky(job, report_progress, is_cancelled):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("transient render glitch")
        return {"output_assets": ["retry_ok"]}

    mgr.register_executor("blender_render", _flaky)
    job = mgr.submit_job(project_id="proj_f", job_type="blender_render", run_async=False)
    assert job.status == "failed"
    assert job.error is not None
    assert "transient render glitch" in job.error["message"]
    assert job.attempt_count == 1

    retried = mgr.retry_job(job.job_id, run_async=False)
    assert retried.status == "succeeded"
    assert retried.attempt_count == 2
    assert retried.output_assets == ["retry_ok"]


def test_job_idempotency(tmp_path):
    mgr = JobManager(tmp_path / "jobs.db")
    calls = {"n": 0}

    def _exec(job, report_progress, is_cancelled):
        calls["n"] += 1
        return {"output_assets": [f"out_{calls['n']}"]}

    mgr.register_executor("film_assembly", _exec)
    j1 = mgr.submit_job(
        project_id="proj_i",
        job_type="film_assembly",
        idempotency_key="assemble:proj_i:rev1",
        run_async=False,
    )
    j2 = mgr.submit_job(
        project_id="proj_i",
        job_type="film_assembly",
        idempotency_key="assemble:proj_i:rev1",
        run_async=False,
    )
    assert j1.job_id == j2.job_id
    assert calls["n"] == 1


def test_job_cancellation(tmp_path):
    mgr = JobManager(tmp_path / "jobs.db")
    started = threading.Event()
    release = threading.Event()

    def _slow(job, report_progress, is_cancelled):
        started.set()
        while not is_cancelled() and not release.is_set():
            time.sleep(0.02)
        return {"output_assets": []}

    mgr.register_executor("ai_video_generation", _slow)
    job = mgr.submit_job(project_id="proj_c", job_type="ai_video_generation", run_async=True)
    assert started.wait(timeout=3.0)

    cancelled = mgr.cancel_job(job.job_id)
    assert cancelled.status == "cancelled"
    release.set()

    final = mgr.wait_for_job(job.job_id, timeout=3.0)
    assert final.status == "cancelled"


def test_job_restart_recovery(tmp_path):
    db = tmp_path / "jobs.db"
    mgr1 = JobManager(db)
    j1 = mgr1.submit_job(project_id="proj_r", job_type="blender_render", run_async=True)
    # Simulate crash while running by forcing status='running' directly in SQLite
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE jobs SET status='running', started_at='2026-01-01T00:00:00Z' WHERE job_id=?", (j1.job_id,))
        conn.commit()

    # Fresh JobManager recovers interrupted jobs on init
    mgr2 = JobManager(db, recover_on_init=True)
    recovered = mgr2.get_job(j1.job_id)
    assert recovered.status == "failed"
    assert recovered.error is not None
    assert "interrupted" in recovered.error["message"].lower()


def test_concurrent_job_submissions(tmp_path):
    mgr = JobManager(tmp_path / "jobs.db")
    mgr.register_executor(
        "media_processing",
        lambda job, report_progress, is_cancelled: {"output_assets": [f"item_{job.input_parameters['idx']}"]},
    )

    jobs = []
    lock = threading.Lock()

    def _submit(i: int):
        j = mgr.submit_job(
            project_id="proj_conc",
            job_type="media_processing",
            input_parameters={"idx": i},
            run_async=True,
        )
        with lock:
            jobs.append(j)

    threads = [threading.Thread(target=_submit, args=(i,)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(jobs) == 12
    for j in jobs:
        done = mgr.wait_for_job(j.job_id, timeout=5.0)
        assert done.status == "succeeded"
    assert len(mgr.list_jobs(project_id="proj_conc", status="succeeded")) == 12


@pytest.mark.skipif(find_blender() is None, reason="Blender executable not installed")
def test_live_blender_render_via_job_manager(tmp_path):
    root = tmp_path / "projects"
    project.create_project(root, "blender_job_demo", title="Blender Job Demo")
    project.save_film(root, "blender_job_demo", _minimal_film("blender_job_demo", duration=0.25))

    mgr = JobManager(root / ".avfs_jobs.db")
    register_default_executors(mgr, root)
    job = mgr.submit_job(
        project_id="blender_job_demo",
        job_type="blender_render",
        input_parameters={
            "backend": "blender",
            "width": 320,
            "height": 180,
            "fps": 12.0,
            "keep_frames": False,
        },
        run_async=False,
    )
    assert job.status == "succeeded", job.error
    raw = mgr.get_job_result(job.job_id) or {}
    res = raw.get("result", {})
    assert res["backend"] == "blender"
    mp4 = Path(res["mp4"])
    assert mp4.is_file() and mp4.stat().st_size > 1000

    # Global Development Output Policy: no stray PNG frames left behind
    pdir = project.resolve_project_dir(root, "blender_job_demo")
    stray_pngs = list((pdir / "renders" / "final").glob("*.png"))
    assert stray_pngs == []

    # Registered in UnifiedAssetRegistry
    assert len(job.output_assets) == 1
    reg = UnifiedAssetRegistry(root)
    asset = reg.get_asset(job.output_assets[0])
    assert asset.asset_type == "video"
    assert asset.media_type == "video"


def test_mock_ai_video_generation_job(tmp_path):
    root = tmp_path / "projects"
    project.create_project(root, "ai_job_demo", title="AI Job Demo")
    mgr = JobManager(root / ".avfs_jobs.db")
    register_default_executors(mgr, root)

    job = mgr.submit_job(
        project_id="ai_job_demo",
        job_type="ai_video_generation",
        input_parameters={"prompt": "Dramatic reaction close-up", "duration": 3.0},
        run_async=False,
    )
    assert job.status == "succeeded", job.error
    assert len(job.output_assets) == 1
    reg = UnifiedAssetRegistry(root)
    asset = reg.get_asset(job.output_assets[0])
    assert asset.media_type == "video"


def test_mcp_job_tools_and_render_final_film(tmp_path):
    root = tmp_path / "projects"
    mcp_server.configure(root)
    mcp_server.create_project("mcp_job_proj", "MCP Job Project")
    mcp_server.update_film("mcp_job_proj", _minimal_film("mcp_job_proj", duration=0.25))

    submitted = mcp_server.submit_job(
        "mcp_job_proj",
        "continuity_review",
        run_async=False,
    )
    assert submitted["status"] == "succeeded"
    fetched = mcp_server.get_job(submitted["job_id"])
    assert fetched["job_id"] == submitted["job_id"]
    listed = mcp_server.list_jobs(project_id="mcp_job_proj")
    assert listed["count"] >= 1

    # render_final_film uses JobManager under the hood while preserving return dict
    res = mcp_server.render_final_film("mcp_job_proj", backend="software", width=160, height=90, fps=12.0)
    assert res["backend"] == "software"
    assert res["mode"] == "final"
    assert res["job_id"]
    assert len(mcp_server.list_jobs(project_id="mcp_job_proj", job_type="blender_render")["jobs"]) == 1


def test_web_studio_jobs_api(tmp_path):
    root = tmp_path / "projects"
    mcp_server.configure(root)
    mcp_server.create_project("web_job_proj", "Web Job Project")
    mcp_server.update_film("web_job_proj", _minimal_film("web_job_proj", duration=0.25))

    srv = create_server(root, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        req = urllib.request.Request(
            f"{base}/api/jobs",
            data=json.dumps(
                {
                    "project_id": "web_job_proj",
                    "job_type": "continuity_review",
                    "run_async": False,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 202
            job = json.loads(resp.read().decode("utf-8"))
        assert job["status"] == "succeeded"

        with urllib.request.urlopen(f"{base}/api/jobs?project_id=web_job_proj", timeout=5) as resp:
            listing = json.loads(resp.read().decode("utf-8"))
        assert listing["count"] >= 1

        with urllib.request.urlopen(f"{base}/api/jobs/{job['job_id']}", timeout=5) as resp:
            single = json.loads(resp.read().decode("utf-8"))
        assert single["job_id"] == job["job_id"]

        # Retry endpoint on succeeded job returns 400
        retry_req = urllib.request.Request(
            f"{base}/api/jobs/{job['job_id']}/retry",
            data=json.dumps({"run_async": False}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(retry_req, timeout=5)
        assert exc_info.value.code == 400
    finally:
        srv.shutdown()
        srv.server_close()


def test_structured_validation_issues(tmp_path):
    with pytest.raises(FilmFormatError) as exc_info:
        validate_film({"id": "bad"})
    issue = exc_info.value.to_issue()
    assert set(issue.keys()) == {"code", "severity", "json_path", "message", "suggested_fix"}
    assert issue["severity"] == "error"

    reg = UnifiedAssetRegistry(tmp_path / "projects")
    film = _minimal_film()
    film["scenes"][0]["shots"][0]["media_asset"] = "missing_clip_01"
    report = validate_film_asset_references(film, reg)
    assert len(report["errors"]) >= 1
    err = report["errors"][0]
    for key in ("code", "severity", "json_path", "message", "suggested_fix"):
        assert key in err
    assert err["severity"] == "error"
    assert err["json_path"] == "scenes[0].shots[0].media_asset"
