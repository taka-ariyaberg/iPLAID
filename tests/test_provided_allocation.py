import math
from iplaid.provided_layout.allocation import (
    ProvidedStock, CompoundDemand, Constraints, plan_compound_allocation,
    SolventTopup, plan_solvent_allocation,
)


def _c(min_nL=2.5, max_nL=5000.0, increment_nL=0.0, final_volume_uL=40.0, cap_uL=0.4):
    return Constraints(min_nL=min_nL, max_nL=max_nL, increment_nL=increment_nL,
                       final_volume_uL=final_volume_uL, cap_uL=cap_uL)


def test_single_stock_single_demand_feasible():
    stocks = [ProvidedStock(conc_mM=10.0, source_plate="SRC", source_well="A1", usable_uL=5.0)]
    demands = [CompoundDemand(target_plate="P1", target_well="B2", target_conc_uM=10.0)]
    result = plan_compound_allocation("Cpd", demands, stocks, _c())
    assert result.failures == []
    assert len(result.assignments) == 1
    a = result.assignments[0]
    assert a.source_well == "A1"
    assert a.stock_mM == 10.0
    assert math.isclose(a.volume_uL, 0.04, rel_tol=1e-9)


def test_pooling_across_same_conc_wells():
    stocks = [
        ProvidedStock(10.0, "SRC", "A1", usable_uL=4.0),
        ProvidedStock(10.0, "SRC", "A2", usable_uL=4.0),
    ]
    demands = [
        CompoundDemand("P1", "B1", 750.0),
        CompoundDemand("P1", "B2", 750.0),
    ]
    result = plan_compound_allocation("Cpd", demands, stocks, _c(max_nL=40000.0, cap_uL=40.0))
    assert result.failures == []
    wells = sorted(a.source_well for a in result.assignments)
    assert wells == ["A1", "A2"]


def test_escalates_to_higher_conc_when_low_runs_dry():
    stocks = [
        ProvidedStock(1.0, "SRC", "A1", usable_uL=0.05),
        ProvidedStock(10.0, "SRC", "A2", usable_uL=50.0),
    ]
    demands = [CompoundDemand("P1", "B1", 100.0)]
    result = plan_compound_allocation("Cpd", demands, stocks, _c(max_nL=40000.0, cap_uL=40.0))
    assert result.failures == []
    assert result.assignments[0].stock_mM == 10.0


def test_below_min_droplet_is_blocked():
    stocks = [ProvidedStock(100.0, "SRC", "A1", usable_uL=50.0)]
    demands = [CompoundDemand("P1", "B1", 1.0)]
    result = plan_compound_allocation("Cpd", demands, stocks, _c())
    assert len(result.failures) == 1
    assert result.failures[0].kind == "below_min"


def test_insufficient_volume_is_blocked_with_numbers():
    stocks = [ProvidedStock(10.0, "SRC", "A1", usable_uL=0.1)]
    demands = [CompoundDemand("P1", "B1", 750.0), CompoundDemand("P1", "B2", 750.0)]
    result = plan_compound_allocation("Cpd", demands, stocks, _c(max_nL=40000.0, cap_uL=40.0))
    assert len(result.failures) == 1
    f = result.failures[0]
    assert f.kind == "insufficient_volume"
    assert f.required_uL is not None and f.available_uL is not None
    assert f.required_uL > f.available_uL
    assert len(f.undispensed_wells) == 2


def test_solvent_topup_pools_pure_wells():
    pure = [ProvidedStock(0.0, "SRC", "H12", usable_uL=5.0),
            ProvidedStock(0.0, "SRC", "G12", usable_uL=5.0)]
    topups = [SolventTopup("P1", "B1", 3.0), SolventTopup("P1", "B2", 3.0)]
    res = plan_solvent_allocation("DMSO", topups, pure, _c(max_nL=40000.0))
    assert res.failures == []
    assert sorted(a.source_well for a in res.assignments) == ["G12", "H12"]


def test_solvent_topup_insufficient_volume_blocks():
    pure = [ProvidedStock(0.0, "SRC", "H12", usable_uL=0.5)]
    topups = [SolventTopup("P1", "B1", 3.0)]
    res = plan_solvent_allocation("DMSO", topups, pure, _c(max_nL=40000.0))
    assert len(res.failures) == 1
    assert res.failures[0].kind == "insufficient_volume"


# Fix A — remaining volume reported after partial fill
def test_insufficient_volume_reports_remaining_after_partial_fill():
    # One well with exactly enough for ONE of two demands; the second fails.
    stocks = [ProvidedStock(10.0, "SRC", "A1", usable_uL=3.0)]
    demands = [CompoundDemand("P1", "B1", 750.0), CompoundDemand("P1", "B2", 750.0)]
    result = plan_compound_allocation("Cpd", demands, stocks, _c(max_nL=40000.0, cap_uL=40.0))
    assert len(result.assignments) == 1            # first demand placed (3 µL)
    assert len(result.failures) == 1
    f = result.failures[0]
    assert f.kind == "insufficient_volume"
    assert f.available_uL == 0.0                   # remaining, not the original 3.0
    assert f.required_uL > f.available_uL


# Fix B — solvent top-up above-max must be its own failure kind
def test_solvent_topup_above_max_is_classified_correctly():
    pure = [ProvidedStock(0.0, "SRC", "H12", usable_uL=100.0)]
    topups = [SolventTopup("P1", "B1", 6.0)]  # 6 µL = 6000 nL > 5000 nL max
    res = plan_solvent_allocation("DMSO", topups, pure, _c(max_nL=5000.0))
    assert len(res.failures) == 1
    assert res.failures[0].kind == "above_max"


# Fix C — compound above_max coverage
def test_above_max_is_blocked():
    # Only a low stock; target needs more volume than the cap allows even at lowest conc.
    stocks = [ProvidedStock(1.0, "SRC", "A1", usable_uL=50.0)]
    # target 1000 µM, 40 µL, 1 mM -> V = 1000*40/1 = 40000 nL; cap_uL=0.4 -> hi=400 nL
    demands = [CompoundDemand("P1", "B1", 1000.0)]
    result = plan_compound_allocation("Cpd", demands, stocks, _c(max_nL=40000.0, cap_uL=0.4))
    assert len(result.failures) == 1
    assert result.failures[0].kind == "above_max"


import pandas as pd
from iplaid.provided_layout.allocation import parse_provided_stocks


def test_parse_provided_stocks_groups_by_compound_key_with_usable_volume():
    raw = pd.DataFrame({
        "cmpdname": ["Dasatinib", "Dasatinib", "DMSO"],
        "conc_mM": [10.0, 1.0, 0.0],
        "solvent": ["DMSO", "DMSO", "DMSO"],
        "source_plate": ["SRC", "SRC", "SRC"],
        "source_well": ["A1", "A2", "H12"],
        "volume_uL": [50.0, 50.0, 60.0],
    })
    stocks, pure = parse_provided_stocks(raw, dead_volume_uL=3.0)
    keys = sorted(stocks.keys())
    assert "dasatinib" in keys
    das = sorted(stocks["dasatinib"], key=lambda s: s.conc_mM)
    assert [s.conc_mM for s in das] == [1.0, 10.0]
    assert das[0].usable_uL == 47.0  # 50 - 3 dead
    assert "dmso" in pure and pure["dmso"][0].usable_uL == 57.0
