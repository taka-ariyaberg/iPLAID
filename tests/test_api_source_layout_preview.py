"""Schema validation for /api/source-layouts/preview (backend.app.preview)."""
from __future__ import annotations

import pytest

from backend.app.preview import validate_source_layout_upload


def _to_bytes(rows: list[str]) -> bytes:
    return ("\n".join(rows) + "\n").encode("utf-8")


HEADER = "cmpdname,conc_mM,solvent,source_plate,source_well,volume_uL"


def test_valid_minimal() -> None:
    csv = _to_bytes([HEADER, "DMSO,0.0,DMSO,P1,A1,50", "Dasatinib,0.1,DMSO,P1,B1,50"])
    summary = validate_source_layout_upload("ok.csv", csv)
    assert summary["rowCount"] == 2


def test_rejects_unparseable_file() -> None:
    with pytest.raises(ValueError, match="parse"):
        validate_source_layout_upload("broken.csv", b"\x00\x01not-a-csv")


def test_rejects_missing_required_column() -> None:
    csv = _to_bytes(["cmpdname,conc_mM,solvent,source_well", "DMSO,0,DMSO,A1"])
    with pytest.raises(ValueError, match="source_plate"):
        validate_source_layout_upload("missing.csv", csv)


def test_rejects_empty_csv() -> None:
    csv = _to_bytes([HEADER])
    with pytest.raises(ValueError, match="no data rows"):
        validate_source_layout_upload("empty.csv", csv)


def test_rejects_blank_required_value() -> None:
    csv = _to_bytes([HEADER, "Dasatinib,0.1,DMSO,P1,,50"])
    with pytest.raises(ValueError, match="Row 1.*source_well"):
        validate_source_layout_upload("blank.csv", csv)


def test_rejects_non_numeric_conc_mM() -> None:
    csv = _to_bytes([HEADER, "Dasatinib,high,DMSO,P1,A1,50"])
    with pytest.raises(ValueError, match="Row 1.*conc_mM"):
        validate_source_layout_upload("bad.csv", csv)


def test_rejects_negative_conc_mM() -> None:
    csv = _to_bytes([HEADER, "Dasatinib,-0.1,DMSO,P1,A1,50"])
    with pytest.raises(ValueError, match="Row 1.*conc_mM"):
        validate_source_layout_upload("neg.csv", csv)


def test_rejects_solvent_inconsistency_per_compound() -> None:
    csv = _to_bytes([
        HEADER,
        "Dasatinib,0.1,DMSO,P1,A1,50",
        "Dasatinib,1.0,Water,P1,B1,50",
    ])
    with pytest.raises(ValueError, match="Inconsistent solvent.*Dasatinib"):
        validate_source_layout_upload("inconsistent.csv", csv)


def test_rejects_duplicate_well() -> None:
    csv = _to_bytes([
        HEADER,
        "Dasatinib,0.1,DMSO,P1,A1,50",
        "Etoposide,10.0,DMSO,P1,A1,50",
    ])
    with pytest.raises(ValueError, match="Duplicate.*A1"):
        validate_source_layout_upload("dup.csv", csv)


def test_rejects_solvent_control_rule_nonzero() -> None:
    # cmpdname == solvent must have conc_mM == 0
    csv = _to_bytes([HEADER, "DMSO,0.5,DMSO,P1,A1,50"])
    with pytest.raises(ValueError, match="solvent-control.*0"):
        validate_source_layout_upload("ctrl.csv", csv)


def test_rejects_compound_with_zero_conc() -> None:
    # Non-solvent rows must have conc_mM > 0
    csv = _to_bytes([HEADER, "Dasatinib,0,DMSO,P1,A1,50"])
    with pytest.raises(ValueError, match="conc_mM > 0"):
        validate_source_layout_upload("zero.csv", csv)


def test_well_address_format_validated() -> None:
    csv = _to_bytes([HEADER, "Dasatinib,0.1,DMSO,P1,!!,50"])
    with pytest.raises(ValueError, match="source_well"):
        validate_source_layout_upload("well.csv", csv)


# ---------------------------------------------------------------------------
# volume_uL column tests
# ---------------------------------------------------------------------------

GOOD = b"cmpdname,conc_mM,solvent,source_plate,source_well,volume_uL\nDasatinib,10,DMSO,SRC,A1,50\nDMSO,0,DMSO,SRC,H12,60\n"


def test_accepts_volume_ul_column():
    out = validate_source_layout_upload("s.csv", GOOD)
    assert "volume_uL" in out["columns"]


def test_missing_volume_ul_rejected():
    no_vol = b"cmpdname,conc_mM,solvent,source_plate,source_well\nDasatinib,10,DMSO,SRC,A1\n"
    try:
        validate_source_layout_upload("s.csv", no_vol)
        assert False, "expected rejection"
    except ValueError as e:
        assert "volume_uL" in str(e)


def test_negative_volume_ul_rejected():
    bad = b"cmpdname,conc_mM,solvent,source_plate,source_well,volume_uL\nDasatinib,10,DMSO,SRC,A1,-5\n"
    try:
        validate_source_layout_upload("s.csv", bad)
        assert False, "expected rejection"
    except ValueError as e:
        assert "volume_uL" in str(e)


def test_nonnumeric_volume_ul_rejected():
    bad = b"cmpdname,conc_mM,solvent,source_plate,source_well,volume_uL\nDasatinib,10,DMSO,SRC,A1,lots\n"
    try:
        validate_source_layout_upload("s.csv", bad)
        assert False, "expected rejection"
    except ValueError as e:
        assert "volume_uL" in str(e)
