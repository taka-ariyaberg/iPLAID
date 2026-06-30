"""API test: POST /api/runs/preview — pre-run rounding-deviation disclosure."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)
SCN = Path(__file__).parent / "scenarios"


def _post_preview(scenario: str, *, provided: bool, config_overrides: dict | None = None):
    src = SCN / scenario
    cfg = json.loads((src / "config.json").read_text())
    if config_overrides:
        cfg.update(config_overrides)
    files = {"layout_file": ("layout.csv", (src / "layout.csv").read_bytes(), "text/csv")}
    if provided:
        files["source_layout_file"] = (
            "source_layout.csv", (src / "source_layout.csv").read_bytes(), "text/csv",
        )
    else:
        files["meta_file"] = ("meta.csv", (src / "meta.csv").read_bytes(), "text/csv")
    resp = client.post("/api/runs/preview", files=files, data={"config_json": json.dumps(cfg)})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_preview_reports_echo_rounding_deviation():
    body = _post_preview("provided_dmso_normalized", provided=True)
    assert body["ok"] is True
    assert body["threshold_pct"] == 5.0
    assert body["threshold_exceeded"] is True
    by_req = {d["requested_uM"]: d for d in body["deviations"]}
    # requested 2.0 µM lands at 1.875 µM on the Echo grid (-6.25%), NOT 2.5.
    assert by_req[2.0]["achieved_uM"] == 1.875
    assert round(by_req[2.0]["deviation_pct"], 2) == -6.25
    assert round(body["max_deviation_pct"], 2) == 6.25


def test_preview_creates_no_job_and_no_jobid():
    body = _post_preview("provided_dmso_normalized", provided=True)
    # Dry-run must not mint a job.
    assert "jobId" not in body


def test_preview_reports_blocking_infeasibility_with_hint():
    body = _post_preview("provided_blocked_minvol", provided=True)
    assert body["ok"] is False
    assert body["blocking_issues"]
    assert isinstance(body["blocking_issues"][0], str)
    # below_min case -> guidance points at stock concentration / target.
    assert isinstance(body["blocking_hint"], str) and body["blocking_hint"]
    assert "stock" in body["blocking_hint"].lower()


def test_preview_above_max_hint_names_the_cap():
    # Force the solvent cap below every transfer -> above_max -> hint must point
    # the user at raising the cap (the fix they had to discover by hand).
    body = _post_preview(
        "provided_dmso_normalized",
        provided=True,
        config_overrides={"max_dmso_pct": 0.001, "solvent_caps_pct": {"dmso": 0.001}},
    )
    assert body["ok"] is False
    assert "cap" in (body["blocking_hint"] or "").lower()
    # Provided path now computes the exact required cap (was meta-path only).
    assert body["cap_recommendations"], "expected a precise cap recommendation"
    rec = body["cap_recommendations"][0]
    assert rec["requiredCapPct"] > rec["configuredCapPct"]
    assert "at least" in body["blocking_hint"].lower()


def test_preview_clean_run_within_threshold_not_exceeded():
    # echo_basic targets are grid-exact -> deviations all ~0, not exceeded.
    body = _post_preview("echo_basic", provided=False)
    assert body["ok"] is True
    assert body["threshold_exceeded"] is False
    assert body["max_deviation_pct"] < 5.0
