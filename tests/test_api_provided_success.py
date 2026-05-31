"""API-layer SUCCESS test for the provided (source-of-truth) layout path.

Regression guard for the bug where run_provided_layout_pipeline returned a
result dict missing keys jobs.py hard-indexes on the SUCCESS path
(target_dmso_ul / max_dmso_ul / preflight_assessment / stock_summary), causing
every successful provided run submitted through the real API to fail with a
KeyError. The golden tests miss this because they call the pipeline directly
and never touch jobs.py.

This submits a FEASIBLE provided-layout run through the same JobStore/create_job
mechanism as the API and asserts the job reaches 'completed' with real artifact
paths in the job record.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)

_SCENARIO = Path(__file__).parent / "scenarios" / "provided_basic"


def _config() -> str:
    return (_SCENARIO / "config.json").read_text(encoding="utf-8")


def _submit_provided_run(layout: bytes, source_layout: bytes, config: str) -> dict:
    files = {
        "layout_file": ("layout.csv", layout, "text/csv"),
        "source_layout_file": ("source_layout.csv", source_layout, "text/csv"),
    }
    resp = client.post("/api/runs", files=files, data={"config_json": config})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _poll_job(job_id: str, *, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            resp = client.get(f"/api/runs/{job_id}")
            if resp.status_code != 200:
                time.sleep(0.05)
                continue
            job = resp.json()
            if job["status"] in {"completed", "failed"}:
                return job
        except Exception:
            pass
        time.sleep(0.05)
    resp = client.get(f"/api/runs/{job_id}")
    return resp.json()


def test_provided_success_completes_with_artifacts() -> None:
    """A FEASIBLE provided-layout run must reach 'completed' (not 'failed').

    Before the fix, jobs.py raised KeyError on result["target_dmso_ul"] (and
    other missing keys) and the job ended 'failed'.
    """
    layout = (_SCENARIO / "layout.csv").read_bytes()
    source_layout = (_SCENARIO / "source_layout.csv").read_bytes()

    job = _submit_provided_run(layout, source_layout, _config())
    final = _poll_job(job["jobId"])

    assert final["status"] == "completed", (
        f"Expected 'completed', got '{final['status']}'. "
        f"error={final.get('error')}"
    )

    # The job record must carry real output artifacts the frontend can download.
    artifacts = final.get("artifacts") or []
    assert artifacts, "completed provided run must expose output artifacts"
    names = {a["name"] for a in artifacts}
    assert any(n.lower().endswith(".csv") for n in names), names

    # SUCCESS-path payload jobs.py builds from the (previously-missing) keys.
    summary = final.get("summary") or {}
    assert "targetDmsoUl" in summary
    assert "maxDmsoUl" in summary
    assert final.get("preflight") is not None
    assert final["preflight"]["ok"] is True


def test_provided_success_artifact_files_exist_on_disk() -> None:
    """Artifact paths recorded in the job must resolve to files that exist."""
    layout = (_SCENARIO / "layout.csv").read_bytes()
    source_layout = (_SCENARIO / "source_layout.csv").read_bytes()

    job = _submit_provided_run(layout, source_layout, _config())
    job_id = job["jobId"]
    final = _poll_job(job_id)

    assert final["status"] == "completed", final.get("error")

    for artifact in final.get("artifacts") or []:
        resp = client.get(f"/api/runs/{job_id}/artifacts/{artifact['name']}")
        assert resp.status_code == 200, (
            f"artifact {artifact['name']} should be downloadable; got {resp.status_code}"
        )
