"""
Verify that run_pipeline_with_inputs routes new-shape source-layout uploads
to run_provided_layout_pipeline (the isolated source-of-truth path) rather
than the meta path.  The key observable difference: provided path uses the
*literal* stock concentration from the uploaded CSV, so Liquid Name carries
"[10.0]", whereas the meta path would derive a different stock via stockfinder.
"""
from pathlib import Path
import json

import pandas as pd
import pytest

from iplaid.pipeline import run_pipeline_with_inputs


def _cfg():
    base = json.loads(
        (Path(__file__).parent / "scenarios" / "echo_basic" / "config.json").read_text()
    )
    base.update(
        {
            "dispenser": "echo",
            "sourceplate_type": "384LDV_DMSO",
            "target_plate_type": "Revvity_384_6007660",
            "protocol_name": "PROVDISPATCH",
            "working_volume_ul": 40,
            "max_dmso_pct": 100.0,
        }
    )
    return base


def test_newshape_source_layout_routes_to_provided_path(tmp_path):
    layout = pd.DataFrame(
        {
            "plateID": ["plate_1", "plate_1"],
            "well": ["B1", "B2"],
            "cmpdname": ["Dasatinib", "DMSO"],
            "CONCuM": [10.0, 0.0],
        }
    )
    src = pd.DataFrame(
        {
            "cmpdname": ["Dasatinib", "DMSO"],
            "conc_mM": [10.0, 0.0],
            "solvent": ["DMSO", "DMSO"],
            "source_plate": ["SRC", "SRC"],
            "source_well": ["A1", "H12"],
            "volume_uL": [12.0, 12.0],
        }
    )
    lp = tmp_path / "layout.csv"
    layout.to_csv(lp, index=False)
    sp = tmp_path / "src.csv"
    src.to_csv(sp, index=False)
    out = tmp_path / "out"
    out.mkdir()

    result = run_pipeline_with_inputs(
        config=_cfg(),
        layout_path=lp,
        meta_path=None,
        output_dir=out,
        source_layout_path=sp,
        include_source_prep=False,
    )

    assert result["source_layout_provided"] is True

    # Provided path uses the literal provided stock (10 mM) — Liquid Name
    # carries "[10.0]", NOT a stockfinder-invented intermediate.
    names = set(result["liquid_table_export"]["Liquid Name"])
    assert any("[10.0]" in n for n in names), (
        f"Expected a liquid name containing '[10.0]' but got: {names}"
    )

    assert Path(result["paths"]["out_protocol"]).exists()

    # Discriminator: the provided runner now returns a contract-complete dict
    # (same keys as the meta path, so absence-checks no longer distinguish the
    # paths). The robust signal is the provided path's preflight assessment,
    # which returns SUCCESS with an EMPTY requirements list, whereas the meta
    # path's assess_preflight_validation populates `requirements`.
    assert result["preflight_assessment"]["ok"] is True
    assert result["preflight_assessment"]["requirements"] == []


def test_newshape_rejects_unknown_target_plate(tmp_path):
    layout = pd.DataFrame({"plateID": ["plate_1", "plate_1"], "well": ["B1", "B2"],
                           "cmpdname": ["Dasatinib", "DMSO"], "CONCuM": [10.0, 0.0]})
    src = pd.DataFrame({"cmpdname": ["Dasatinib", "DMSO"], "conc_mM": [10.0, 0.0],
                        "solvent": ["DMSO", "DMSO"], "source_plate": ["SRC", "SRC"],
                        "source_well": ["A1", "H12"], "volume_uL": [12.0, 12.0]})
    lp = tmp_path / "layout.csv"; layout.to_csv(lp, index=False)
    sp = tmp_path / "src.csv"; src.to_csv(sp, index=False)
    out = tmp_path / "out"; out.mkdir()
    cfg = _cfg(); cfg["target_plate_type"] = "NOT_A_REAL_PLATE"
    with pytest.raises(ValueError, match="catalog"):
        run_pipeline_with_inputs(config=cfg, layout_path=lp, meta_path=None,
            output_dir=out, source_layout_path=sp, include_source_prep=False)
