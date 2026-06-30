"""API-layer test: ProvidedLayoutPreflightError must surface as a structured
preflight assessment in the job status, identical to the meta-path
PreflightAssessmentError handling.
"""
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


# ---------------------------------------------------------------------------
# Helpers — mirror test_api_runs.py style
# ---------------------------------------------------------------------------

def _layout_blocked_minvol() -> bytes:
    """Layout from tests/scenarios/provided_blocked_minvol: Dasatinib at 0.1 µM."""
    return (
        "plateID,well,cmpdname,CONCuM\n"
        "plate_1,B1,Dasatinib,0.1\n"
        "plate_1,A1,DMSO,0\n"
    ).encode("utf-8")


def _source_layout_blocked_minvol() -> bytes:
    """Source layout from provided_blocked_minvol: stock too concentrated for Echo min-vol."""
    return (
        "cmpdname,conc_mM,solvent,source_plate,source_well,volume_uL\n"
        "Dasatinib,100,DMSO,SRC,A1,12\n"
        "DMSO,0,DMSO,SRC,H12,12\n"
    ).encode("utf-8")


def _config_echo() -> str:
    """Config matching provided_blocked_minvol/config.json."""
    return json.dumps({
        "user_name": "tester",
        "protocol_name": "blocked_minvol",
        "dispenser": "echo",
        "sourceplate_type": "384LDV_DMSO",
        "target_plate_type": "Revvity_384_6007660",
        "dilution_solvent": "DMSO",
        "working_volume_ul": 40.0,
        "max_dmso_pct": 100.0,
        "source_prep_overage_pct": 30,
        "min_pipette_volume_uL": 1.0,
        "source_well_fill_pct": 70,
        "standard_prep_volume_uL": 100.0,
        "output_timestamp_format": "FROZEN-TIMESTAMP",
        "layout_file": "layout.csv",
    })


def _submit_provided_run(layout: bytes, source_layout: bytes, config: str) -> dict:
    """POST /api/runs with a source_layout_file (no meta_file) and return the initial job dict."""
    files = {
        "layout_file": ("layout.csv", layout, "text/csv"),
        "source_layout_file": ("source_layout.csv", source_layout, "text/csv"),
    }
    resp = client.post("/api/runs", files=files, data={"config_json": config})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _poll_job(job_id: str, *, timeout: float = 10.0) -> dict:
    """Poll GET /api/runs/{job_id} until status is terminal or timeout.

    Retries silently on transient JSON errors — the background thread writes
    status.json atomically via a tmp-rename, but multiple concurrent test threads
    can occasionally catch a 500 on the read side when the job store is under
    heavy contention from parallel tests.
    """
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
            # Transient read / JSON error — retry
            pass
        time.sleep(0.05)
    # Last attempt — let failures propagate
    resp = client.get(f"/api/runs/{job_id}")
    return resp.json()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_provided_preflight_block_surfaces_structured_assessment() -> None:
    """A provided-path run that fails preflight must write the structured
    assessment into job.preflight (and job.error.preflight), not leave them null.

    This mirrors the meta-path PreflightAssessmentError handling in jobs.py
    and is the regression guard for Task 14.
    """
    job = _submit_provided_run(
        _layout_blocked_minvol(),
        _source_layout_blocked_minvol(),
        _config_echo(),
    )
    job_id = job["jobId"]

    final = _poll_job(job_id)

    assert final["status"] == "failed", (
        f"Expected 'failed', got '{final['status']}'. "
        "The infeasible source-layout should have triggered a preflight block."
    )

    preflight = final.get("preflight")
    assert preflight is not None, (
        "job.preflight must not be null for a ProvidedLayoutPreflightError. "
        "The handler is likely missing the isinstance check for the new error type."
    )
    assert preflight["ok"] is False
    assert preflight.get("blockingIssueCount", 0) > 0
    assert len(preflight.get("blockingIssues", [])) > 0

    # error.preflight must mirror top-level preflight
    error = final.get("error") or {}
    assert error.get("preflight") == preflight, (
        "error.preflight should mirror the top-level preflight assessment."
    )


def test_provided_preflight_block_has_details() -> None:
    """The assessment.details list must contain per-compound failure info."""
    job = _submit_provided_run(
        _layout_blocked_minvol(),
        _source_layout_blocked_minvol(),
        _config_echo(),
    )
    final = _poll_job(job["jobId"])

    assert final["status"] == "failed"
    preflight = final.get("preflight") or {}
    details = preflight.get("details", [])
    assert len(details) > 0, "assessment.details must be populated for blocking failures"
    # Each detail item must have the expected compound key
    for item in details:
        assert "compound" in item
