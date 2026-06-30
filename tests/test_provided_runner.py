import json
from pathlib import Path
import pandas as pd
from iplaid.provided_layout.runner import run_provided_layout_pipeline
from iplaid.io import validate_config_dict, build_output_paths, find_project_root


def test_provided_runner_feasible_writes_protocol(tmp_path):
    root = find_project_root(None)
    cfg = validate_config_dict({
        "dispenser": "echo", "sourceplate_type": "384LDV_DMSO",
        "target_plate_type": "Revvity_384_6007660",
        "protocol_name": "PROV", "user_name": "tester",
        "working_volume_ul": 40, "max_dmso_pct": 100.0,
        "layout_file": "layout.csv",
        # Minimal extra REQUIRED_CONFIG_KEYS:
        "meta_file": "meta.csv",
        "source_prep_overage_pct": 0.0,
        "min_pipette_volume_uL": 1.0,
        "dilution_solvent": "DMSO",
        "source_well_fill_pct": 80.0,
        "standard_prep_volume_uL": 100.0,
        "output_timestamp_format": "%Y%m%d_%H%M%S",
    })
    layout = pd.DataFrame({
        "plateID": ["plate_1", "plate_1"], "well": ["B1", "B2"],
        "cmpdname": ["Dasatinib", "DMSO"], "CONCuM": [10.0, 0.0],
    })
    src = pd.DataFrame({
        "cmpdname": ["Dasatinib", "DMSO"], "conc_mM": [10.0, 0.0],
        "solvent": ["DMSO", "DMSO"], "source_plate": ["SRC", "SRC"],
        "source_well": ["A1", "H12"], "volume_uL": [12.0, 12.0],
    })
    lp = tmp_path / "layout.csv"; layout.to_csv(lp, index=False)
    sp = tmp_path / "src.csv"; src.to_csv(sp, index=False)
    out = tmp_path / "out"; out.mkdir()
    result = run_provided_layout_pipeline(
        root=root, cfg=cfg,
        layout_path=lp, source_layout_path=sp,
        output_paths=build_output_paths(out, cfg),
        include_source_prep=False,
    )
    assert result["source_layout_provided"] is True
    assert Path(result["paths"]["out_protocol"]).exists()


def test_provided_runner_writes_source_plate_summary_artifact(tmp_path):
    """With include_source_prep=True the runner must WRITE the source-plate summary
    and register it on paths["out_source_prep"] — otherwise jobs.py omits it from
    the downloadable artifacts for provided-layout runs."""
    root = find_project_root(None)
    cfg = validate_config_dict({
        "dispenser": "echo", "sourceplate_type": "384LDV_DMSO",
        "target_plate_type": "Revvity_384_6007660",
        "protocol_name": "PROV", "user_name": "tester",
        "working_volume_ul": 40, "max_dmso_pct": 100.0,
        "layout_file": "layout.csv",
        "meta_file": "meta.csv",
        "source_prep_overage_pct": 0.0,
        "min_pipette_volume_uL": 1.0,
        "dilution_solvent": "DMSO",
        "source_well_fill_pct": 80.0,
        "standard_prep_volume_uL": 100.0,
        "output_timestamp_format": "%Y%m%d_%H%M%S",
    })
    layout = pd.DataFrame({
        "plateID": ["plate_1", "plate_1"], "well": ["B1", "B2"],
        "cmpdname": ["Dasatinib", "DMSO"], "CONCuM": [10.0, 0.0],
    })
    src = pd.DataFrame({
        "cmpdname": ["Dasatinib", "DMSO"], "conc_mM": [10.0, 0.0],
        "solvent": ["DMSO", "DMSO"], "source_plate": ["SRC", "SRC"],
        "source_well": ["A1", "H12"], "volume_uL": [12.0, 12.0],
    })
    lp = tmp_path / "layout.csv"; layout.to_csv(lp, index=False)
    sp = tmp_path / "src.csv"; src.to_csv(sp, index=False)
    out = tmp_path / "out"; out.mkdir()
    result = run_provided_layout_pipeline(
        root=root, cfg=cfg,
        layout_path=lp, source_layout_path=sp,
        output_paths=build_output_paths(out, cfg),
        include_source_prep=True,
    )
    prep_path = result["paths"]["out_source_prep"]
    assert prep_path is not None
    assert Path(prep_path).exists()
    assert result["source_prep_instructions"]
