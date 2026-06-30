"""End-to-end byte-equal regression: run_pipeline_with_inputs against captured goldens.

These tests lock the iDOT and Echo CSV outputs against reference files in tests/scenarios/.
A diff here means the pipeline output bytes changed — intentional or not.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from iplaid.pipeline import run_pipeline_with_inputs
from iplaid.provided_layout.preflight import ProvidedLayoutPreflightError


SCENARIOS_DIR = Path(__file__).parent / "scenarios"


def _run_golden(fixture_name: str, tmp_path: Path) -> dict:
    """Copy a golden fixture into tmp_path and run the pipeline against it."""
    src = SCENARIOS_DIR / fixture_name
    work = tmp_path / fixture_name
    work.mkdir(parents=True)
    shutil.copy(src / "layout.csv", work / "layout.csv")
    shutil.copy(src / "meta.csv", work / "meta.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"
    out_dir.mkdir()
    return run_pipeline_with_inputs(
        config=cfg,
        layout_path=work / "layout.csv",
        meta_path=work / "meta.csv",
        output_dir=out_dir,
        include_source_prep=False,
    )


def _read_bytes(p) -> bytes:
    return Path(p).read_bytes()


# ---- iDOT goldens -----------------------------------------------------------


def test_idot_basic_protocol_byte_equal(tmp_path: Path, freeze_now) -> None:
    result = _run_golden("idot_basic", tmp_path)
    expected = _read_bytes(SCENARIOS_DIR / "idot_basic" / "expected_protocol.csv")
    assert _read_bytes(result["paths"]["out_idot"]) == expected


def test_idot_basic_liquids_byte_equal(tmp_path: Path, freeze_now) -> None:
    result = _run_golden("idot_basic", tmp_path)
    expected = _read_bytes(SCENARIOS_DIR / "idot_basic" / "expected_liquids.csv")
    assert _read_bytes(result["paths"]["out_liquids"]) == expected


def test_idot_basic_imeta_byte_equal(tmp_path: Path, freeze_now) -> None:
    result = _run_golden("idot_basic", tmp_path)
    expected = _read_bytes(SCENARIOS_DIR / "idot_basic" / "expected_imeta.csv")
    assert _read_bytes(result["paths"]["out_imeta"]) == expected


def test_idot_omitted_vs_explicit_dispenser_field(tmp_path: Path, freeze_now) -> None:
    """cfg with dispenser='idot' produces identical output to cfg with the field omitted."""
    src = SCENARIOS_DIR / "idot_basic"
    work = tmp_path / "explicit"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    shutil.copy(src / "meta.csv", work / "meta.csv")
    cfg = json.loads((src / "config.json").read_text())
    cfg["dispenser"] = "idot"
    out_dir = work / "out"; out_dir.mkdir()
    result = run_pipeline_with_inputs(
        config=cfg,
        layout_path=work / "layout.csv",
        meta_path=work / "meta.csv",
        output_dir=out_dir,
        include_source_prep=False,
    )
    expected = _read_bytes(SCENARIOS_DIR / "idot_basic" / "expected_protocol.csv")
    assert _read_bytes(result["paths"]["out_idot"]) == expected


# ---- Echo goldens -----------------------------------------------------------


def test_echo_basic_byte_equal(tmp_path: Path, freeze_now) -> None:
    result = _run_golden("echo_basic", tmp_path)
    expected = _read_bytes(SCENARIOS_DIR / "echo_basic" / "expected_protocol.csv")
    assert _read_bytes(result["paths"]["out_idot"]) == expected


def test_echo_basic_imeta_byte_equal(tmp_path: Path, freeze_now) -> None:
    """Echo iMETA (meta path) — locks the dispenser-aware achieved concentration.
    A regression to the iDOT %05.2f formatter would change the recorded volumes
    and concentrations and fail here."""
    result = _run_golden("echo_basic", tmp_path)
    expected = _read_bytes(SCENARIOS_DIR / "echo_basic" / "expected_imeta.csv")
    assert _read_bytes(result["paths"]["out_imeta"]) == expected


def test_echo_basic_source_prep_byte_equal(tmp_path: Path, freeze_now) -> None:
    """Echo source-prep TXT matches the echo_basic golden byte-for-byte."""
    src = SCENARIOS_DIR / "echo_basic"
    work = tmp_path / "echo_prep"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    shutil.copy(src / "meta.csv",   work / "meta.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"; out_dir.mkdir()
    r = run_pipeline_with_inputs(
        config=cfg,
        layout_path=work / "layout.csv",
        meta_path=work / "meta.csv",
        output_dir=out_dir,
        include_source_prep=True,
    )
    expected = _read_bytes(src / "expected_source_prep.txt")
    assert _read_bytes(r["paths"]["out_source_prep"]) == expected


def test_idot_basic_source_prep_byte_equal(tmp_path: Path, freeze_now) -> None:
    """iDOT source-prep TXT matches the idot_basic golden byte-for-byte.
    Locks the pure-solvent ("Use pure DMSO") block so it can never go missing
    again — the previous regression that silently filtered solvent-control
    entries had no golden to catch it."""
    src = SCENARIOS_DIR / "idot_basic"
    work = tmp_path / "idot_prep"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    shutil.copy(src / "meta.csv",   work / "meta.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"; out_dir.mkdir()
    r = run_pipeline_with_inputs(
        config=cfg,
        layout_path=work / "layout.csv",
        meta_path=work / "meta.csv",
        output_dir=out_dir,
        include_source_prep=True,
    )
    expected = _read_bytes(src / "expected_source_prep.txt")
    assert _read_bytes(r["paths"]["out_source_prep"]) == expected


# ---- Supplied source-plate-layout goldens -----------------------------------


def test_echo_with_supplied_source_layout_byte_equal(tmp_path: Path, freeze_now) -> None:
    """Echo + supplied source-plate layout matches the echo_with_layout golden."""
    src = SCENARIOS_DIR / "echo_with_layout"
    work = tmp_path / "echo_layout"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    shutil.copy(src / "meta.csv", work / "meta.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"; out_dir.mkdir()
    r = run_pipeline_with_inputs(
        config=cfg,
        layout_path=work / "layout.csv",
        meta_path=work / "meta.csv",
        output_dir=out_dir,
        include_source_prep=False,
        source_layout_path=src / "source_layout.csv",
    )
    expected = _read_bytes(src / "expected_protocol.csv")
    assert _read_bytes(r["paths"]["out_idot"]) == expected


def test_idot_with_supplied_source_layout_byte_equal(tmp_path: Path, freeze_now) -> None:
    """iDOT round-trip: re-feed the idot_basic liquids CSV as a supplied layout → byte-equal."""
    src = SCENARIOS_DIR / "idot_basic"
    work = tmp_path / "idot_with_layout_roundtrip"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    shutil.copy(src / "meta.csv", work / "meta.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"; out_dir.mkdir()
    r = run_pipeline_with_inputs(
        config=cfg,
        layout_path=work / "layout.csv",
        meta_path=work / "meta.csv",
        output_dir=out_dir,
        include_source_prep=False,
        source_layout_path=src / "expected_liquids.csv",
    )
    expected = _read_bytes(src / "expected_protocol.csv")
    assert _read_bytes(r["paths"]["out_idot"]) == expected


def test_idot_with_layout_scenario_byte_equal(tmp_path: Path, freeze_now) -> None:
    """idot_with_layout scenario: uploaded source_layout.csv places wells in
    non-default positions; protocol must honor those wells exactly."""
    src = SCENARIOS_DIR / "idot_with_layout"
    work = tmp_path / "idot_with_layout"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    shutil.copy(src / "meta.csv", work / "meta.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"; out_dir.mkdir()
    r = run_pipeline_with_inputs(
        config=cfg,
        layout_path=work / "layout.csv",
        meta_path=work / "meta.csv",
        output_dir=out_dir,
        include_source_prep=False,
        source_layout_path=src / "source_layout.csv",
    )
    expected = _read_bytes(src / "expected_protocol.csv")
    assert _read_bytes(r["paths"]["out_idot"]) == expected


# ---- Source-of-truth (provided-layout) goldens ------------------------------
#
# These scenarios use the NEW-SHAPE source_layout.csv
# (cmpdname,conc_mM,solvent,source_plate,source_well,volume_uL) and meta_path=None.
# The pipeline routes to run_provided_layout_pipeline, which is a fully isolated
# path from the meta/stockfinder path.


def test_provided_basic_byte_equal(tmp_path: Path, freeze_now) -> None:
    """Single Dasatinib stock (10 mM); two target concentrations.

    Hand-calc:
      10 µM  → 10*40/10 = 40 nL  (exact 2.5 multiple, no rounding)
       1 µM  → 4 nL → rounds to 5 nL  (4/2.5=1.6, round→2, 2*2.5=5)
    DMSO normalization target = 40 nL; B2 topup = 35 nL; A1 control = 40 nL.
    """
    src = SCENARIOS_DIR / "provided_basic"
    work = tmp_path / "provided_basic"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"; out_dir.mkdir()
    r = run_pipeline_with_inputs(
        config=cfg,
        layout_path=work / "layout.csv",
        meta_path=None,
        output_dir=out_dir,
        include_source_prep=False,
        source_layout_path=src / "source_layout.csv",
    )
    expected = _read_bytes(src / "expected_protocol.csv")
    assert _read_bytes(r["paths"]["out_idot"]) == expected


def test_provided_dmso_normalized_imeta_byte_equal(tmp_path: Path, freeze_now) -> None:
    """Echo iMETA (provided new-shape path) — the EXP01-style case. Locks the
    truthful achieved concentration: requested 2.0 µM lands at 1.875 µM (7.5 nL),
    NOT the 2.5 µM the old iDOT-formatter bug produced."""
    src = SCENARIOS_DIR / "provided_dmso_normalized"
    work = tmp_path / "provided_dmso_imeta"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"; out_dir.mkdir()
    r = run_pipeline_with_inputs(
        config=cfg,
        layout_path=work / "layout.csv",
        meta_path=None,
        output_dir=out_dir,
        include_source_prep=False,
        source_layout_path=src / "source_layout.csv",
    )
    expected = _read_bytes(src / "expected_imeta.csv")
    assert _read_bytes(r["paths"]["out_imeta"]) == expected


def test_provided_escalation_byte_equal(tmp_path: Path, freeze_now) -> None:
    """Low-concentration well runs dry → both demands escalate to 10 mM well.

    Two Dasatinib stocks: 1 mM with 0.05 µL usable (3.05 µL - 3.0 µL dead),
    10 mM with 9 µL usable. Two target wells at 100 µM.

    Hand-calc:
      at 1 mM: V = 100*40/1 = 4000 nL = 4 µL each; well A1 usable = 0.05 µL → cannot fit.
      at 10 mM: V = 100*40/10 = 400 nL = 0.4 µL each; well A2 has 9 µL → fits both.
    Both assignments use stock 10 mM / well A02. liquid_table must contain
    [Dasatinib][10.0] and must NOT contain [Dasatinib][1.0].
    """
    src = SCENARIOS_DIR / "provided_escalation"
    work = tmp_path / "provided_escalation"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"; out_dir.mkdir()
    r = run_pipeline_with_inputs(
        config=cfg,
        layout_path=work / "layout.csv",
        meta_path=None,
        output_dir=out_dir,
        include_source_prep=False,
        source_layout_path=src / "source_layout.csv",
    )
    # Byte-equal protocol check
    expected = _read_bytes(src / "expected_protocol.csv")
    assert _read_bytes(r["paths"]["out_idot"]) == expected
    # Escalation check: only 10 mM used in liquid table
    liquid_names = set(r["liquid_table_export"]["Liquid Name"])
    assert "[Dasatinib][10.0]" in liquid_names, "10 mM stock must appear in liquid table"
    assert "[Dasatinib][1.0]" not in liquid_names, "1 mM stock must NOT appear (ran dry → escalated)"


def test_provided_blocked_volume_raises(tmp_path: Path) -> None:
    """Cumulative shortage: single tiny well cannot fill four target wells → blocks.

    Stock A1: 10 mM, 3.05 µL total (0.05 µL usable). Four wells at 100 µM each
    need 0.4 µL apiece (1.6 µL total) — far exceeding the 0.05 µL usable.
    Expects ProvidedLayoutPreflightError with 'not enough volume' in the message.
    """
    src = SCENARIOS_DIR / "provided_blocked_volume"
    work = tmp_path / "provided_blocked_volume"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"; out_dir.mkdir()
    with pytest.raises(ProvidedLayoutPreflightError) as exc_info:
        run_pipeline_with_inputs(
            config=cfg,
            layout_path=work / "layout.csv",
            meta_path=None,
            output_dir=out_dir,
            include_source_prep=False,
            source_layout_path=src / "source_layout.csv",
        )
    assert "not enough volume" in str(exc_info.value.assessment["blockingIssues"][0])


def test_provided_blocked_minvol_raises(tmp_path: Path) -> None:
    """Target concentration too low for Echo minimum droplet → blocks.

    Stock: 100 mM Dasatinib. Target: 0.1 µM.
    V_nL = 0.1*40/100 = 0.04 nL → rounds to 0 nL < 2.5 nL minimum.
    Expects ProvidedLayoutPreflightError with details[0]['kind'] == 'below_min'.
    """
    src = SCENARIOS_DIR / "provided_blocked_minvol"
    work = tmp_path / "provided_blocked_minvol"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"; out_dir.mkdir()
    with pytest.raises(ProvidedLayoutPreflightError) as exc_info:
        run_pipeline_with_inputs(
            config=cfg,
            layout_path=work / "layout.csv",
            meta_path=None,
            output_dir=out_dir,
            include_source_prep=False,
            source_layout_path=src / "source_layout.csv",
        )
    assert exc_info.value.assessment["details"][0]["kind"] == "below_min"


def test_provided_dmso_normalized_byte_equal(tmp_path: Path, freeze_now) -> None:
    """DMSO carrier normalization: Imatinib well gets top-up from pure-DMSO well.

    Dasatinib 10 µM (40 nL) and Imatinib 2 µM (8 nL → rounds to 7.5 nL) share DMSO.
    Normalization target = max carrier = 40 nL.

    Hand-calc top-ups:
      Imatinib well B2:  40 - 7.5 = 32.5 nL from H12
      DMSO control A1:  40 nL from H12
    All top-up sourced from pure-DMSO well H12; all volumes are 2.5 nL multiples.
    """
    src = SCENARIOS_DIR / "provided_dmso_normalized"
    work = tmp_path / "provided_dmso_normalized"
    work.mkdir()
    shutil.copy(src / "layout.csv", work / "layout.csv")
    cfg = json.loads((src / "config.json").read_text())
    out_dir = work / "out"; out_dir.mkdir()
    r = run_pipeline_with_inputs(
        config=cfg,
        layout_path=work / "layout.csv",
        meta_path=None,
        output_dir=out_dir,
        include_source_prep=False,
        source_layout_path=src / "source_layout.csv",
    )
    expected = _read_bytes(src / "expected_protocol.csv")
    assert _read_bytes(r["paths"]["out_idot"]) == expected
