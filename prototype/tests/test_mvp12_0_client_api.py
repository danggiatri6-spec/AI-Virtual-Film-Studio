"""MVP-12.0 Unified Client API, Auth, Queued Resume, and Local Core Launch tests."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from avfs import mcp_server
from avfs.jobs import JobManager
from avfs.server import StudioBackend, create_server


def test_loopback_auth_health_runtime_project_and_sse(tmp_path):
    root = tmp_path / "projects"
    token = "secret-session-token-123"
    srv = create_server(root, host="127.0.0.1", port=0, auth_token=token)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        # /api/health is accessible without token and reports auth_required=True
        with urllib.request.urlopen(f"{base}/api/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
        assert health["status"] == "ok"
        assert health["auth_required"] is True

        # Protected endpoints reject missing token with 401
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(f"{base}/api/projects", timeout=5)
        assert exc_info.value.code == 401

        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

        # Runtime status
        with urllib.request.urlopen(urllib.request.Request(f"{base}/api/runtime", headers=headers), timeout=5) as resp:
            rt = json.loads(resp.read().decode("utf-8"))
        assert rt["mode"] == "local"
        assert "job_counts" in rt

        # Create project & fetch project detail
        req_create = urllib.request.Request(
            f"{base}/api/projects",
            data=json.dumps({"project_id": "mvp12_demo", "title": "雨夜重逢", "kind": "film"}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req_create, timeout=5) as resp:
            assert resp.status == 201

        with urllib.request.urlopen(urllib.request.Request(f"{base}/api/projects/mvp12_demo", headers=headers), timeout=5) as resp:
            detail = json.loads(resp.read().decode("utf-8"))
        assert detail["project_id"] == "mvp12_demo"
        assert detail["scene_count"] >= 1

        # Import script via /api/projects/<pid>/script
        req_script = urllib.request.Request(
            f"{base}/api/projects/mvp12_demo/script",
            data=json.dumps({"script": "Maya sits on the sofa.\nLiam walks toward Maya."}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req_script, timeout=5) as resp:
            imp = json.loads(resp.read().decode("utf-8"))
        assert imp["shots"] == 2

        # Submit preview job and read SSE events
        req_prev = urllib.request.Request(
            f"{base}/api/projects/mvp12_demo/preview",
            data=json.dumps({"backend": "software"}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req_prev, timeout=5) as resp:
            job = json.loads(resp.read().decode("utf-8"))
        jid = job["job_id"]

        with urllib.request.urlopen(urllib.request.Request(f"{base}/api/jobs/{jid}/events", headers=headers), timeout=10) as resp:
            raw_sse = resp.read().decode("utf-8")
        assert '"succeeded"' in raw_sse

        # Assets endpoint
        with urllib.request.urlopen(urllib.request.Request(f"{base}/api/assets", headers=headers), timeout=5) as resp:
            assets = json.loads(resp.read().decode("utf-8"))
        assert "assets" in assets
    finally:
        srv.shutdown()
        srv.server_close()


def test_queued_jobs_auto_resume_on_backend_restart(tmp_path):
    root = tmp_path / "projects"
    mcp_server.configure(root)
    mcp_server.create_project("resume_proj", "Resume Proj")

    # Pre-seed a queued continuity_review job without dispatching it
    mgr = JobManager(root / ".avfs_jobs.db")
    q_job = mgr.submit_job(project_id="resume_proj", job_type="continuity_review", run_async=False)
    assert q_job.status == "queued"

    # StudioBackend registers default executors and calls resume_queued_jobs()
    backend = StudioBackend(root)
    done = backend.job_manager.wait_for_job(q_job.job_id, timeout=5.0)
    assert done.status == "succeeded"


def test_python_core_cli_launch_handshake(tmp_path):
    root = tmp_path / "projects"
    src_dir = Path(__file__).resolve().parents[1] / "src"
    token = "cli-launch-token"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(src_dir)
    env["PYTHONUNBUFFERED"] = "1"

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "avfs.server",
            "--host",
            "127.0.0.1",
            "--port",
            "0",
            "--projects-root",
            str(root),
            "--auth-token",
            token,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        line = proc.stdout.readline().strip()
        info = json.loads(line)
        assert info["status"] == "listening"
        assert info["host"] == "127.0.0.1"
        port = info["port"]

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
        assert health["status"] == "ok"
        assert health["auth_required"] is True

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/projects",
            headers={"Authorization": f"Bearer {token}"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert "projects" in data
    finally:
        proc.terminate()
        proc.wait(timeout=5)
