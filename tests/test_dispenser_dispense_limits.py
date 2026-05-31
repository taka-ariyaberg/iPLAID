import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_idot_catalog_max_transfer_is_30ul_not_reservoir():
    specs = json.loads((PROJECT_ROOT / "data" / "idot_source_plate_specs.json").read_text())
    for plate, spec in specs.items():
        # 30 µL = 30000 nL is the real iDOT max single transfer; 80000 was the
        # reservoir volume mis-stored as the per-transfer max.
        assert spec["dispense_max_nL_aq"] == 30000, f"{plate} max not corrected"
        # Well capacity stays on effective_reservoir_uL.
        assert spec["effective_reservoir_uL"] == 80
