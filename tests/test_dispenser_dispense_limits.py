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


from iplaid.dispensers import get_dispenser
from iplaid.io import get_source_plate_spec


def _specs(name):
    disp = get_dispenser(name)
    return disp, disp.load_plate_specs(PROJECT_ROOT)


def test_idot_min_is_per_plate_from_catalog():
    disp, specs = _specs("idot")
    s100 = get_source_plate_spec(specs, "S.100 Plate")
    s200 = get_source_plate_spec(specs, "S.200 Plate")
    assert disp.min_dispense_nL(s100) == 8.0
    assert disp.min_dispense_nL(s200) == 30.0
    assert disp.max_dispense_nL(s100) == 30000.0


def test_echo_min_max_is_global_ignores_plate():
    disp, specs = _specs("echo")
    ldv = get_source_plate_spec(specs, "384LDV_DMSO")
    pp = get_source_plate_spec(specs, "384PP_DMSO2")
    assert disp.min_dispense_nL(ldv) == 2.5
    assert disp.min_dispense_nL(pp) == 2.5
    assert disp.max_dispense_nL(ldv) == 5000.0
    assert disp.max_dispense_nL(pp) == 5000.0


from iplaid.validators_preflight import get_min_pipette_volume_nl


def test_preflight_min_pipette_matches_catalog_for_idot():
    assert get_min_pipette_volume_nl("S.200") == 30.0
    assert get_min_pipette_volume_nl("S.100 Plate") == 8.0
    assert get_min_pipette_volume_nl("S.60 Plate") == 8.0
